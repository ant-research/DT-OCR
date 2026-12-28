"""复核官方评分日志和逐页分数，并与 notebook 总分对齐。"""

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import fmean


def page_means(samples, key=None):
    groups = defaultdict(list)
    for sample, value in samples.items():
        groups[sample.rsplit("_[", 1)[0]].append(value[key] if key else value)
    return [100 * fmean(values) for values in groups.values()]


def verify_score(result):
    def load(name):
        return json.loads((result / f"predictions_quick_match_{name}.json").read_bytes())

    stages = load("stage_execution")
    match = stages["page_match"]
    expected = {
        "page_count": 1651,
        "workers": 16,
        "match_timeout_sec": 2520,
        "quick_match_truncated_timeout_sec": 2520,
    }
    if any(match[k] != v for k, v in expected.items()):
        raise ValueError("Unexpected quick_match settings or page count")
    if any(item["count"] for item in match["fallbacks"].values()):
        raise ValueError("Inspect match fallbacks before comparing scores")
    for category, metric in [("display_formula", "CDM"), ("table", "TEDS")]:
        item = stages["metrics"][category][metric]
        if item["workers"] != 16 or any(v for k, v in item.items() if k.endswith("case_count")):
            raise ValueError(f"Check worker count and exceptions in {category}/{metric}")
    tables = load("table_per_table_TEDS")
    pages = {
        "text_edit": list(load("text_block_per_page_edit").values()),
        "CDM": page_means(load("display_formula_per_sample_CDM")),
        "TEDS": page_means(tables, "TEDS"),
        "TEDS_S": page_means(tables, "TEDS_structure_only"),
        "ReadED": list(load("reading_order_per_page_edit").values()),
    }
    computed = {k: fmean(values) for k, values in pages.items()}
    # The official Overall uses text similarity. Keep the reported distance unchanged.
    computed["overall"] = 100 * fmean(
        (1 - computed["text_edit"], computed["CDM"] / 100, computed["TEDS"] / 100)
    )
    m = load("metric_result")
    official = {
        "text_edit": m["text_block"]["all"]["Edit_dist"]["ALL_page_avg"],
        "CDM": 100 * m["display_formula"]["page"]["CDM"]["ALL"],
        "TEDS": 100 * m["table"]["page"]["TEDS"]["ALL"],
        "TEDS_S": 100 * m["table"]["page"]["TEDS_structure_only"]["ALL"],
        "ReadED": m["reading_order"]["all"]["Edit_dist"]["ALL_page_avg"],
        "overall": load("run_summary")["notebook_metric_summary"]["overall_notebook"],
    }
    for key, value in computed.items():
        if not math.isfinite(value) or not math.isclose(
            value, official[key], abs_tol=1e-8, rel_tol=0
        ):
            raise ValueError(f"Score mismatch for {key}: {value} vs {official[key]}")
    # Publish the exact official values after the independent per-page check.
    return {**official, "valid_pages": {k: len(v) for k, v in pages.items()}}


def check_saved_score(path, score):
    """Check a downloaded score without modifying its source files."""
    saved = json.loads(path.read_bytes())
    if "text" in saved and "text_edit" not in saved:
        # Older summaries stored text similarity as a percentage.
        saved["text_edit"] = 1 - saved.pop("text") / 100
        counts = saved["valid_pages"]
        counts["text_edit"] = counts.pop("text")
    if saved.keys() != score.keys() or saved["valid_pages"] != score["valid_pages"]:
        raise ValueError("Downloaded metric list or page counts differ")
    for key in score.keys() - {"valid_pages"}:
        if not math.isclose(saved[key], score[key], rel_tol=0, abs_tol=1e-8):
            raise ValueError(f"Downloaded score differs for {key}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("--check-existing", type=Path, help="Verify an existing score.json")
    args = parser.parse_args()
    verified = verify_score(args.result)
    if args.check_existing:
        check_saved_score(args.check_existing, verified)
    print(json.dumps(verified, indent=2, allow_nan=False))
