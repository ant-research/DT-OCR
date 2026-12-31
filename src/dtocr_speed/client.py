"""Concurrent HTTP page client returning DT-OCR's public Page and Document types."""

import base64
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from dtocr.config import DTOCRConfig
from dtocr.io.pages import render
from dtocr.schema import Block, Document, Page

DEFAULT_URL = "http://127.0.0.1:39725"
_RETRYABLE_STATUSES = frozenset({502, 503, 504})
_MAX_TRANSIENT_RETRIES = 2


def to_page(item, index):
    return Page(
        index, item["width"], item["height"], item["markdown"]["text"], [Block(**b) for b in item["blocks"]]
    )


class HPSClient:
    def __init__(self, url=DEFAULT_URL, concurrency=160, config=None):
        if concurrency < 1:
            raise ValueError("Page concurrency must be positive")
        self.config = config or DTOCRConfig()
        self.url = url.rstrip("/")
        self.concurrency = concurrency
        self.http = httpx.Client(
            base_url=self.url,
            trust_env=False,
            follow_redirects=False,
            timeout=self.config.generation.request_timeout,
            limits=httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency),
        )
        self.workers = ThreadPoolExecutor(max_workers=concurrency)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.workers.shutdown(wait=True)
        self.http.close()

    def check_ready(self):
        response = self.http.get("/health/ready", timeout=10)
        response.raise_for_status()
        data = response.json()
        if not data["ready"] or data["model"] != self.config.model:
            raise RuntimeError("HPS is not serving the configured model")

    def request(self, path):
        payload = base64.b64encode(Path(path).read_bytes()).decode("ascii")
        request_body = {"file": payload, "fileType": 1}
        response = None
        for attempt in range(_MAX_TRANSIENT_RETRIES + 1):
            try:
                response = self.http.post("/layout-parsing", json=request_body)
            except (httpx.RemoteProtocolError, httpx.ConnectError, httpx.ReadError):
                if attempt >= _MAX_TRANSIENT_RETRIES:
                    raise
                time.sleep(0.1 * (attempt + 1))
                continue
            if response.status_code in _RETRYABLE_STATUSES and attempt < _MAX_TRANSIENT_RETRIES:
                time.sleep(0.1 * (attempt + 1))
                continue
            break
        response.raise_for_status()
        body = response.json()
        if body["errorCode"] != 0:
            raise RuntimeError(body["errorMsg"])
        (item,) = body["result"]["layoutParsingResults"]
        if item["model"] != self.config.model:
            raise RuntimeError("HPS model mismatch")
        return item

    def batch(self, paths, start=1):
        """One pre-rendered PNG/JPEG per path. Return pages in input order."""
        return [to_page(item, i) for i, item in enumerate(self.workers.map(self.request, paths), start)]

    def parse_to(self, source, output, documents=8):
        """Share one bounded page pool across documents, preserving DT-OCR output paths."""
        from dtocr.cli import jobs

        if documents < 1:
            raise ValueError("--documents must be positive")
        tasks = jobs(Path(source), Path(output))
        for _, dest in tasks:
            if dest.exists():
                raise FileExistsError(f"Choose a new output path: {dest}")

        def parse_one(task):
            src, dest = task
            doc = self.parse(src)
            doc.save(dest)
            return f"{src} -> {dest} ({doc.page_count} pages)"

        with ThreadPoolExecutor(max_workers=documents) as renderers:
            for result in renderers.map(parse_one, tasks):
                print(result, flush=True)

    def parse(self, source):
        """Render images/PDF using DT-OCR limits. The server controls recognition settings."""
        path = Path(source)
        complete, pending = {}, {}

        def collect():
            for future in wait(pending, return_when=FIRST_COMPLETED).done:
                index, image = pending.pop(future)
                complete[index] = to_page(future.result(), index)
                image.unlink()

        # Overlap rendering with network I/O. Do not remove pages that a
        # worker may still be reading, even when rendering fails mid-document.
        with (
            TemporaryDirectory(prefix="dtocr-speed-") as tmp,
            closing(render(path, Path(tmp), self.config)) as images,
        ):
            try:
                for index, image in enumerate(images, 1):
                    pending[self.workers.submit(self.request, image)] = (index, image)
                    if len(pending) >= self.concurrency:
                        collect()
                while pending:
                    collect()
            finally:
                for future in pending:
                    future.cancel()
                wait(pending)
        pages = [complete[i] for i in sorted(complete)]
        metadata = {
            "key": None,
            "backend": "hps",
            "concurrency": self.concurrency,
            "blank_pages": [p.page_id for p in pages if not p.markdown.strip()],
            "empty_regions": sum(not b.content for p in pages for b in p.blocks if b.type != "skip"),
        }
        return Document(self.config.model, path.name, pages, metadata)
