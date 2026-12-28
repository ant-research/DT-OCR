"""Match per-page Markdown to OmniDocBench GT or an ordered image JSONL, without scoring."""
import argparse
from collections import Counter
import json
from pathlib import Path


def expected_names(gt, images):
    if gt:
        pages = json.loads(gt.read_bytes())
        paths = [row["page_info"]["image_path"] for row in pages]
    else:
        paths = []
        with images.open(encoding="utf-8-sig") as f:
            for line in f:
                name, = json.loads(line)["images"]
                paths.append(name)
    names = [Path(p).stem + ".md" for p in paths]
    duplicates = [name for name, n in Counter(names).items() if n > 1]
    if not names or duplicates:
        raise ValueError(f"Expected distinct, nonempty page IDs. Duplicates: {duplicates[:5]}")
    return set(names)


def inspect_predictions(pred, expected):
    if not pred.is_dir():
        raise NotADirectoryError(pred)
    present = set()
    blanks = []
    for path in sorted(pred.glob("*.md")):
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Expected a regular file: {path}")
        data = path.read_bytes()
        if not data.decode("utf-8-sig").strip():
            blanks.append(path.name)
        present.add(path.name)
    missing = sorted(expected - present)
    extra = sorted(present - expected)
    return dict(expected=len(expected), present=len(expected & present),
                missing=missing, extra=extra, blank=blanks, complete=not (missing or extra))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, required=True)
    ref = parser.add_mutually_exclusive_group(required=True)
    ref.add_argument("--gt", type=Path, help="OmniDocBench.json")
    ref.add_argument("--images-jsonl", type=Path)
    parser.add_argument("--count", type=int, help="Expected size of the reference set")
    opts = parser.parse_args()
    expected = expected_names(opts.gt, opts.images_jsonl)
    if opts.count is not None and len(expected) != opts.count:
        parser.error(f"Expected {opts.count} reference pages, got {len(expected)}")
    report = inspect_predictions(opts.predictions, expected)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
