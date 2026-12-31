"""One bounded FIFO and one HTTP connection pool per layout-parsing instance."""

import asyncio
import threading
from concurrent.futures import Future

import aiohttp

_RETRYABLE_STATUSES = frozenset({502, 503, 504})
_MAX_TRANSIENT_RETRIES = 2


class RegionPool:
    def __init__(self, config, limit=200):
        if len(config.urls) != 1 or limit < 1:
            raise ValueError("Use one vLLM endpoint and a positive region limit per instance")
        self.config = config
        self.limit = limit
        self.timeout = config.generation.request_timeout
        self.ready = Future()
        self.slots = threading.BoundedSemaphore(limit)
        self._closing = threading.Event()
        self.thread = threading.Thread(target=self._run, name="region-http", daemon=True)
        self.thread.start()
        self.ready.result(timeout=30)

    def _run(self):
        try:
            try:
                import uvloop
            except ImportError:
                asyncio.run(self._serve())
            else:
                uvloop.run(self._serve())
        except Exception as exc:
            if not self.ready.done():
                self.ready.set_exception(exc)
            else:
                raise

    async def _serve(self):
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue(maxsize=self.limit)
        self.stop = asyncio.Event()
        connector = aiohttp.TCPConnector(limit=self.limit, limit_per_host=self.limit, keepalive_timeout=2)
        headers = {"Authorization": f"Bearer {self.config.api_key or 'local'}"}
        async with aiohttp.ClientSession(
            connector=connector,
            headers=headers,
            trust_env=False,
            timeout=aiohttp.ClientTimeout(total=self.timeout),
        ) as session:
            workers = [asyncio.create_task(self._worker(session)) for _ in range(self.limit)]
            self.ready.set_result(True)
            await self.stop.wait()
            await self.queue.join()
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            while not self.queue.empty():
                _, future = self.queue.get_nowait()
                self.slots.release()
                if not future.done():
                    future.set_exception(RuntimeError("Region pool closed"))
                self.queue.task_done()

    async def _post_once(self, session, url, payload):
        for attempt in range(_MAX_TRANSIENT_RETRIES + 1):
            try:
                async with session.post(url, json=payload, allow_redirects=False) as response:
                    if response.status == 200:
                        return await response.json()
                    if response.status in _RETRYABLE_STATUSES and attempt < _MAX_TRANSIENT_RETRIES:
                        await asyncio.sleep(0.1 * (attempt + 1))
                        continue
                    snippet = (await response.text())[:200].strip()
                    detail = f": {snippet}" if snippet else ""
                    raise RuntimeError(f"vLLM HTTP {response.status}{detail}")
            except (
                aiohttp.ServerDisconnectedError,
                aiohttp.ClientConnectionError,
                aiohttp.ClientOSError,
            ):
                if attempt >= _MAX_TRANSIENT_RETRIES:
                    raise
                await asyncio.sleep(0.1 * (attempt + 1))

    async def _worker(self, session):
        url = self.config.urls[0] + "/chat/completions"
        while True:
            payload, future = await self.queue.get()
            self.slots.release()
            try:
                if not future.set_running_or_notify_cancel():
                    continue
                data = await self._post_once(session, url, payload)
                choice = data["choices"][0]
                reason = choice["finish_reason"]
                if reason not in ("stop", "length"):
                    raise RuntimeError(f"Unexpected vLLM finish_reason: {reason}")
                future.set_result(
                    {
                        "raw": choice["message"]["content"] or "",
                        "reason": reason,
                        "tokens": data["usage"]["completion_tokens"],
                    }
                )
            except Exception as exc:  # noqa: BLE001 - deliver all per-call errors to the submitting thread
                if not future.done():
                    future.set_exception(exc)
            finally:
                self.queue.task_done()
                del payload, future

    def submit(self, content, *, presence_penalty=None):
        if self._closing.is_set():
            raise RuntimeError("Region pool is closing")
        cfg = self.config
        gen = cfg.generation
        payload = {
            "model": cfg.model,
            "messages": [{"role": "user", "content": content}],
            "temperature": gen.temperature,
            "top_p": gen.top_p,
            "max_tokens": gen.max_tokens,
            "presence_penalty": gen.presence_penalty if presence_penalty is None else presence_penalty,
            "repetition_penalty": gen.repetition_penalty,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        # Reserve a queued slot before posting to the loop. This bounds pending PNGs
        # even when many pages prepare crops faster than vLLM can consume them.
        if not self.slots.acquire(timeout=self.timeout):
            raise TimeoutError("Region queue full")
        future = Future()
        try:
            if self._closing.is_set():
                raise RuntimeError("Region pool is closing")
            self.loop.call_soon_threadsafe(self.queue.put_nowait, (payload, future))
        except Exception:
            self.slots.release()
            raise
        return future

    def close(self):
        self._closing.set()
        if self.thread.is_alive():
            self.loop.call_soon_threadsafe(self.stop.set)
            self.thread.join(timeout=2 * self.timeout + 5)
            if self.thread.is_alive():
                raise TimeoutError("Region pool did not drain")
