"""Triton Python backend. Request order is stable even when a page fails."""

import base64
import json
import os
import tempfile
import traceback
from dataclasses import asdict
from pathlib import Path

import numpy as np
import triton_python_backend_utils as pb

from dtocr.config import DTOCRConfig
from dtocr_speed.engine import SpeedEngine


def _error(exc):
    traceback.print_exception(type(exc), exc, exc.__traceback__)
    return pb.InferenceResponse(error=pb.TritonError(f"Page failed: {type(exc).__name__}"))


class TritonPythonModel:
    def initialize(self, args):
        self.name = args["model_instance_name"]
        cfg = DTOCRConfig(
            layout_model="/layout", layout_device=os.getenv("DTOCR_LAYOUT_DEVICE", "gpu:0"), concurrency=200
        )
        self.engine = SpeedEngine(cfg, retries=os.getenv("DTOCR_RETRIES", "0") == "1")

    def execute(self, requests):
        responses = [None] * len(requests)
        with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
            paths, valid = [], []
            for i, request in enumerate(requests):
                try:
                    value = pb.get_input_tensor_by_name(request, "input").as_numpy().item()
                    data = json.loads(value)
                    raw = base64.b64decode(data["file"], validate=True)
                    suffix = ".png" if raw.startswith(b"\x89PNG") else ".jpg"
                    path = Path(tmp) / f"{i}{suffix}"
                    path.write_bytes(raw)
                    valid.append((i, data["logId"]))
                    paths.append(path)
                except Exception as exc:  # noqa: BLE001 - return per-request errors to Triton
                    responses[i] = _error(exc)
            jobs = self.engine.run_batch(paths)
            for (i, log_id), job in zip(valid, jobs, strict=True):
                try:
                    page, answers, meta = job.result()
                    item = {
                        "markdown": {"text": page.markdown},
                        "width": page.width,
                        "height": page.height,
                        "blocks": [asdict(b) for b in page.blocks],
                        "regions": answers,
                        "meta": meta,
                        "model": self.engine.config.model,
                        "instance": self.name,
                        "layout_device": self.engine.config.layout_device,
                        "retries_enabled": self.engine.retries,
                    }
                    obj = {
                        "logId": log_id,
                        "errorCode": 0,
                        "errorMsg": "Success",
                        "result": {"layoutParsingResults": [item]},
                    }
                    buf = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                    output = pb.Tensor("output", np.array([[buf.encode()]], dtype=object))
                    responses[i] = pb.InferenceResponse(output_tensors=[output])
                except Exception as exc:  # noqa: BLE001 - isolate failures from other pages in the batch
                    responses[i] = _error(exc)
        return responses

    def finalize(self):
        if hasattr(self, "engine"):
            self.engine.close()
