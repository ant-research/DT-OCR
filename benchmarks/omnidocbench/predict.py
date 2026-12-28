"""Run OmniDocBench inference against one or more vLLM endpoints with PP-DocLayoutV4."""

import argparse
import csv
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from dtocr import DTOCRConfig
from dtocr.backend.scheduler import EndpointPool
from dtocr.layout.detector import (
    LAYOUT_CPU_THREADS,
    LAYOUT_WORKERS,
    build_detector,
    detect,
    predict,
    resolve_layout_device,
)
from dtocr.postprocess.region import merge_page_to_markdown
from dtocr.recognition.cropping import load_paddlex_cropper
from dtocr.recognition.recognize import recognize_regions
from scripts.check_ocr_predictions import inspect_predictions

OMNIDOCBENCH_PAGES = 1651
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def collect_images(image_dir: Path):
    if not image_dir.is_dir():
        raise NotADirectoryError(f"Image directory not found: {image_dir}")
    files = sorted(
        (p for p in image_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES),
        key=lambda p: p.name,
    )
    if len(files) != OMNIDOCBENCH_PAGES or len({p.stem for p in files}) != OMNIDOCBENCH_PAGES:
        raise ValueError(
            f"OmniDocBench requires {OMNIDOCBENCH_PAGES} distinct images in {image_dir} (found {len(files)})"
        )
    print(f"Found {OMNIDOCBENCH_PAGES} OmniDocBench images in {image_dir}")
    return [(p.name, {"images": [str(p.resolve())]}) for p in files]


def detect_layouts(rows, model_dir: Path, device: str = "auto"):
    config = json.loads((ROOT / "config/layout.json").read_bytes())
    indexed = [(i, row) for i, (_, row) in enumerate(rows)]
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    resolved = resolve_layout_device(device)
    print(f"Running PP-DocLayoutV4 on {resolved} for {len(indexed)} pages...", flush=True)
    if resolved.startswith("gpu"):
        detector = build_detector(Path(model_dir), config, device=resolved)
        pages = sorted(detect(indexed, detector))
    else:
        os.environ.update(
            CUDA_VISIBLE_DEVICES="",
            OMP_NUM_THREADS=str(LAYOUT_CPU_THREADS),
            OPENBLAS_NUM_THREADS="1",
            MKL_NUM_THREADS=str(LAYOUT_CPU_THREADS),
        )
        jobs = [(indexed[i::LAYOUT_WORKERS], Path(model_dir), config, "cpu") for i in range(LAYOUT_WORKERS)]
        with ProcessPoolExecutor(LAYOUT_WORKERS) as pool:
            pages = sorted(item for part in pool.map(predict, jobs) for item in part)
    return [page for _, page in pages]


def write_pages(pages, output_dir: Path, primary: bool = False):
    name = "primary_results.jsonl" if primary else "results.jsonl"
    with (output_dir / name).open("x", encoding="utf-8") as out:
        for page in pages:
            md = merge_page_to_markdown(
                page["layout_result"],
                include_footnote=True,
                rescue_title_like_header=True,
                unwrap_single_cell_table=True,
            )
            if not primary:
                stem = Path(page["image_path"]).stem
                (output_dir / f"{stem}.md").write_text(md or "", encoding="utf-8")
            record = {
                "image_path": page["image_path"],
                "layout_result": page["layout_result"],
                "markdown_result": md,
            }
            print(json.dumps(record, ensure_ascii=False), file=out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--vllm-url")
    parser.add_argument("--model")
    parser.add_argument("--layout-model", type=Path)
    parser.add_argument(
        "--layout-device",
        help="Layout detector device: auto (GPU if available, else CPU), gpu:0, cuda:0, or cpu",
    )
    parser.add_argument("--concurrency", type=int, default=128)
    args = parser.parse_args()
    cfg = DTOCRConfig(
        **{k: v for k, v in vars(args).items() if k not in ("images", "output") and v is not None}
    )
    layout_model = Path(cfg.layout_model) if cfg.layout_model else ROOT / "assets/layout"
    if not layout_model.is_dir():
        parser.error(
            f"Layout model directory not found: {layout_model} (pass --layout-model or set DTOCR_LAYOUT_MODEL)"
        )
    if args.output.exists():
        parser.error("Choose a new output directory")
    rows = collect_images(args.images)
    detected = detect_layouts(rows, layout_model, device=cfg.layout_device)
    pages = [
        {
            "image_path": r["images"][0],
            "layout_result": r["layout_result"],
            "crop_geometry": {k: r[k] for k in ("image_size", "layout_shape_mode", "page_correction")},
        }
        for r in detected
    ]
    folder = args.output
    folder.mkdir(parents=True)
    pred = folder / "predictions"
    pred.mkdir()
    spec = dict(
        model=cfg.model,
        weight_source="external endpoint (unverified)",
        layout_source="fresh",
        pages=len(pages),
        workers_per_endpoint=cfg.concurrency,
        endpoints=len(cfg.urls),
        generation=asdict(cfg.generation),
    )
    (folder / "checkpoint.json").write_text(json.dumps(spec, indent=2))
    with EndpointPool(cfg.urls, cfg.concurrency, folder, cfg.api_key) as pool:
        primary = recognize_regions(
            pages, pool, pred, cfg.generation, load_paddlex_cropper(), model=cfg.model, progress=True
        )
    with (folder / "requests.csv").open() as src:
        calls = list(csv.DictReader(src))
    actual = {(int(r["page_index"]), int(r["region"])) for r in calls}
    expected = {
        (i, j)
        for i, page in enumerate(pages)
        for j, block in enumerate(page["layout_result"])
        if block["task_type"] != "skip"
    }
    if (
        actual != expected
        or not expected
        or any(c["success"] != "1" or not 1 <= int(c["concurrent"]) <= cfg.concurrency for c in calls)
    ):
        raise RuntimeError("Incomplete inference or transport errors")
    write_pages(pages, pred)
    write_pages(primary, pred, primary=True)
    names = {Path(name).stem + ".md" for name, _ in rows}
    coverage = inspect_predictions(pred, names)
    (folder / "coverage.json").write_text(
        json.dumps(coverage, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    if not coverage["complete"]:
        raise RuntimeError("Incomplete output, see coverage.json")
    (folder / "inference.done").write_text(f"{len(names)} pages, {len(calls)} requests\n")
    print("Ready for ./benchmarks/omnidocbench/evaluate.sh", folder)


if __name__ == "__main__":
    main()
