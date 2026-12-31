"""Pipeline one stateful detector with concurrent page preparation and region I/O."""

import base64
import hashlib
import threading
from concurrent.futures import Future, ThreadPoolExecutor, wait
from io import BytesIO

from dtocr.layout.detector import detect
from dtocr.pipeline import page_result
from dtocr.postprocess.formula import formula_syntax_issue
from dtocr.postprocess.otsl import convert_otsl_to_html
from dtocr.postprocess.repetition_guard import analyze_repetition
from dtocr.recognition.cropping import crop_paddlex_region, fit_image, load_paddlex_cropper
from dtocr.recognition.prompts import FORMULA_RETRY_INSTRUCTION, PROMPTS

from .layout import detector_for
from .regions import RegionPool


def assemble(layout, answers, index=1, page_rules=True):
    """Map by region ID, never by network completion order. Consumes layout."""
    regions = layout["layout_result"]
    expected = {j for j, region in enumerate(regions) if region["task_type"] != "skip"}
    for answer in answers:
        j = answer["j"]
        if j not in expected or regions[j]["task_type"] != answer["kind"]:
            raise ValueError(f"Unexpected region {j}")
        expected.remove(j)
        retry = answer.get("retry")
        chosen = answer
        if retry:
            regions[j][retry["key"]] = {"adopted": retry["adopted"]}
            if retry["adopted"]:
                chosen = retry
        text = chosen["raw"].strip()
        if answer["kind"] == "table" and text:
            try:
                text = convert_otsl_to_html(text)
            except Exception:  # noqa: BLE001 - keep raw table text if OTSL parsing fails
                pass
        regions[j]["merged"] = text
    if expected:
        raise ValueError(f"Missing regions {sorted(expected)}")
    return page_result(index, {"layout_result": regions, "crop_geometry": layout}, page_rules=page_rules)


def _issue(answer, kind, gen):
    text = answer["raw"].strip()
    if not text:
        return None
    if kind == "formula" and formula_syntax_issue(text):
        return "vlm_formula_retry"
    if analyze_repetition(
        text,
        finish_reason=answer["reason"],
        same_character_run=gen.retry_same_character_run,
        min_repeats=gen.retry_min_repeats,
        min_repeated_chars=gen.retry_min_repeated_chars,
        min_ratio=gen.retry_min_ratio,
        max_unit_chars=gen.retry_max_unit_chars,
    )["suspicious"]:
        return "vlm_repetition_retry"
    return None


class SpeedEngine:
    """One instance per Triton worker. Only the caller touches the detector."""

    def __init__(self, config, *, retries=False, layout_batch=4, page_workers=16, region_limit=200):
        if min(layout_batch, page_workers, region_limit) < 1:
            raise ValueError("Batch and worker limits must be positive")
        self.config = config
        self.retries = retries
        self.layout_batch = layout_batch
        self.detector = detector_for(config, layout_batch)
        self.pool = RegionPool(config, region_limit)
        self.pages = ThreadPoolExecutor(max_workers=page_workers, thread_name_prefix="dtocr-page")
        self.local = threading.local()
        self.lock = threading.Lock()
        self._cropper_lock = threading.Lock()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.pages.shutdown(wait=True)
        self.pool.close()

    def _encode_region(self, path, layout, j):
        reader, cropper = self.local.cropper
        regions = layout["layout_result"]
        region = regions[j]
        with crop_paddlex_region(
            path,
            region=region,
            geometry=layout,
            read_rgb=reader,
            crop_by_boxes=cropper,
            page_regions=regions,
        ) as image:
            buf = BytesIO()
            fit_image(image).save(buf, format="PNG")
        png = buf.getvalue()
        digest = hashlib.sha256(png).hexdigest()
        url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        return digest, url

    def _submit_encoded(self, task_type, url, retry=None):
        prompt = PROMPTS[task_type]
        penalty = None
        if retry == "vlm_formula_retry":
            prompt = prompt.rstrip() + "\n" + FORMULA_RETRY_INSTRUCTION
        elif retry == "vlm_repetition_retry":
            penalty = self.config.generation.retry_presence_penalty
        content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": url}}]
        return self.pool.submit(content, presence_penalty=penalty)

    def _submit(self, path, layout, j, retry=None):
        digest, url = self._encode_region(path, layout, j)
        task_type = layout["layout_result"][j]["task_type"]
        return digest, self._submit_encoded(task_type, url, retry=retry)

    def _page(self, layout, index, group_size):
        path = layout["images"][0]
        if not hasattr(self.local, "cropper"):
            with self._cropper_lock:
                self.local.cropper = load_paddlex_cropper()
        reader, _ = self.local.cropper
        jobs = []
        corrections = []
        timeout = self.config.generation.request_timeout + 30
        try:
            for j, region in enumerate(layout["layout_result"]):
                if region["task_type"] != "skip":
                    digest, url = self._encode_region(path, layout, j)
                    future = self._submit_encoded(region["task_type"], url)
                    jobs.append((j, region["task_type"], digest, url if self.retries else None, future))
            answers = []
            gen = self.config.generation
            for j, kind, digest, cached_url, future in jobs:
                answer = dict(j=j, kind=kind, crop=digest, **future.result(timeout=timeout))
                answers.append(answer)
                if self.retries and (key := _issue(answer, kind, gen)):
                    retry = self._submit_encoded(kind, cached_url, retry=key)
                    corrections.append((answer, key, retry))
            for answer, key, retry in corrections:
                try:
                    result = retry.result(timeout=timeout)
                    ok = bool(result["raw"].strip()) and not _issue(result, answer["kind"], gen)
                    answer["retry"] = dict(key=key, adopted=ok, **result)
                except Exception as exc:  # noqa: BLE001 - retain the primary answer if correction fails
                    answer["retry"] = {"key": key, "adopted": False, "error": type(exc).__name__}
            page = assemble(layout, answers, index=index, page_rules=self.config.page_rules)
            effective_reasons = [
                a["retry"]["reason"] if a.get("retry", {}).get("adopted") else a["reason"] for a in answers
            ]
            meta = {
                "layout_batch": group_size,
                "regions": len(answers),
                "retries": len(corrections),
                "trunc": sum(reason == "length" for reason in effective_reasons),
                "tokens": sum(
                    a["tokens"] + (a["retry"]["tokens"] if a.get("retry") and "tokens" in a["retry"] else 0)
                    for a in answers
                ),
            }
            return page, answers, meta
        except BaseException:
            for *_, future in jobs:
                future.cancel()
            for *_, retry in corrections:
                retry.cancel()
            raise
        finally:
            # Triton reuses page worker threads; do not retain full pages between calls.
            if hasattr(reader, "cache_clear"):
                reader.cache_clear()

    def run_batch(self, paths, start=1):
        """One Triton batch. Failures stay attached to the affected page."""
        paths = list(paths)
        jobs = []
        with self.lock:
            for offset in range(0, len(paths), self.layout_batch):
                group = paths[offset : offset + self.layout_batch]
                rows = [(i, {"images": [str(p)]}) for i, p in enumerate(group, start + offset)]
                try:
                    results = detect(rows, self.detector)
                except Exception as exc:  # noqa: BLE001 - isolate bad pages from healthy siblings
                    if len(rows) == 1:
                        failed = Future()
                        failed.set_exception(exc)
                        jobs.append(failed)
                        continue
                    for row in rows:
                        try:
                            (i, layout), = detect([row], self.detector)
                        except Exception as row_exc:  # noqa: BLE001 - attach detector error to this page only
                            failed = Future()
                            failed.set_exception(row_exc)
                            jobs.append(failed)
                        else:
                            jobs.append(self.pages.submit(self._page, layout, i, 1))
                    continue
                # While the next group is being detected, finish this group's crops and I/O.
                for i, layout in results:
                    jobs.append(self.pages.submit(self._page, layout, i, len(group)))
        wait(jobs)
        return jobs

    def batch(self, paths, start=1):
        """In-process integration for pre-rendered DT-OCR page paths."""
        return [job.result()[0] for job in self.run_batch(paths, start)]
