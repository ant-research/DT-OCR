# OmniDocBench v1.6

**English** · [简体中文](README_zh-CN.md) · [Scoring configuration](../../config/evaluation.yaml)

| Model | Overall ↑ | Text Edit ↓ | Formula CDM ↑ | Table TEDS ↑ | Table TEDS-S ↑ |
|:---|---:|---:|---:|---:|---:|
| DT-OCR-1.0 | 97.83 | 0.0251 | 98.90 | 97.11 | 98.75 |

The [comparison chart](../../docs/assets/omnidocbench-v1.6-comparison.png) reports a text score of 97.49, equivalent to a Text Edit of approximately 0.0251.

## Metrics

- **Text Edit ↓** is the normalized edit distance from `text_block.all.Edit_dist.ALL_page_avg`. It ranges from 0 to 1. Lower is better. The table shows four decimal places.
- **Formula CDM ↑** measures formula similarity.
- **Table TEDS ↑** measures similarity in both table structure and cell content.
- **Table TEDS-S ↑** measures structure alone. It comes from `TEDS_structure_only` and does not contribute to Overall.
- **Overall ↑** is the official score. The evaluator gives equal weight to text similarity, Formula CDM and Table TEDS, then scales the mean to 100. Text similarity is used only in this calculation.

The four higher-is-better metrics use a 100-point scale and appear with two decimal places. The evaluator aggregates formula and table scores within each page, then averages across eligible pages for each metric.

## Reproduction setup

### Download images and annotations

[Hugging Face dataset](https://huggingface.co/datasets/opendatalab/OmniDocBench) · [Browse 1,651 page images](https://huggingface.co/datasets/opendatalab/OmniDocBench/tree/aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec/images) · [Download OmniDocBench.json](https://huggingface.co/datasets/opendatalab/OmniDocBench/resolve/aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec/OmniDocBench.json?download=true)

Install the [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/en/guides/cli) and download the revision that matches this benchmark snapshot.

~~~bash
DATA_DIR="$HOME/datasets/OmniDocBench"
REVISION=aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec

hf download opendatalab/OmniDocBench --repo-type dataset --revision "$REVISION" --local-dir "$DATA_DIR" --include 'images/*'
export IMAGES="$DATA_DIR/images"

hf download opendatalab/OmniDocBench OmniDocBench.json --repo-type dataset --revision "$REVISION" --local-dir "$DATA_DIR"
export GT="$DATA_DIR/OmniDocBench.json"
~~~

### Prepare inference and scoring

Run the following commands from the repository root. Use a new output directory for each run.

1. Set `IMAGES` to the absolute path of the 1,651-page image directory and `GT` to the absolute path of `OmniDocBench.json`. `predict.py` scans the image directory in sorted filename order and runs **PP-DocLayoutV4** layout detection (`--layout-model` / `DTOCR_LAYOUT_MODEL`, defaulting to `assets/layout`; `--layout-device` defaults to `auto`, using GPU when `paddlepaddle-gpu` is installed — ~2 min for 1,651 pages at ~2.8 GB VRAM — and falling back to 8 CPU processes otherwise).
2. Follow the [deployment guide](../../docs/deployment.md) to install dependencies, download weights, and launch the vLLM recognition service. See the [decoding parameters](../../config/generation.json).
3. On the scoring host, install Docker, set `GT` to the path of `OmniDocBench.json`, and pull the official OmniDocBench Docker image (`ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204`, per the [OmniDocBench README](https://github.com/opendatalab/OmniDocBench/blob/main/README.md)). `EVALUATION_IMAGE` defaults to this image; override it only if you use a custom tag or mirror.

### Run inference (single-GPU or multi-GPU)

Launch one or more vLLM replicas with `scripts/start.sh` (which defaults to `--gpu-memory-utilization 0.85`, `--max-num-seqs 2048`, and `VLLM_BATCH_INVARIANT=0`; set `VLLM_BATCH_INVARIANT=1` to force batch-invariant decoding with `--attention-backend FLASH_ATTN`):

~~~bash
# Single GPU (reproduces 97.83 on one 80 GB A800)
bash scripts/start.sh --model /path/to/weights --gpus 0 --port 8000

# Multi-GPU (e.g., 8 GPUs; start.sh prints the comma-separated DTOCR_VLLM_URL)
# bash scripts/start.sh --model /path/to/weights --gpus 0,1,2,3,4,5,6,7 --port 8000
~~~

In a second terminal, export the `DTOCR_VLLM_URL` printed by `scripts/start.sh` and run `benchmarks/omnidocbench/predict.py`:

~~~bash
export DTOCR_VLLM_URL=http://127.0.0.1:8000/v1
export DTOCR_LAYOUT_MODEL="$PWD/assets/layout"
python benchmarks/omnidocbench/predict.py --images "$IMAGES" --output runs/example --concurrency 128
~~~

`--concurrency` sets the per-endpoint request concurrency (default `128`, configurable from `1` to `2048`), and `--layout-device` selects `auto` (recommended, GPU if available), `gpu:0`, or `cpu`. With the defaults above on a single 80 GB A800 GPU, this reproduces **97.83** overall (Text Edit 0.0249, Formula CDM 98.87, Table TEDS 97.11, Table TEDS-S 98.74). When pointing `DTOCR_VLLM_URL` to multiple comma-separated endpoints, `predict.py` automatically distributes region requests across all GPUs. The run records settings in `checkpoint.json` and observed concurrency peaks in `concurrency.json`.

### Run the official evaluator

Scoring uses the official pre-built OmniDocBench Docker image (`ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204`, bundling Python 3.10, TeX Live 2025, ImageMagick 7.1.1-47, and Ghostscript 9.55.0) as documented in the [OmniDocBench README](https://github.com/opendatalab/OmniDocBench/blob/main/README.md).

Pull (and optionally verify) the image on the scoring host:

~~~bash
docker pull ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204

# Optional: verify the runtime inside the image
docker run --rm --entrypoint bash \
  ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204 \
  -lc 'bash script/verify_repro_runtime.sh'
~~~

Run our wrapper script on the output directory containing `predictions/` (which mounts [config/evaluation.yaml](../../config/evaluation.yaml) with 16 workers and 2,520-second matching timeouts, runs `pdf_validation.py`, and verifies the scores):

~~~bash
./benchmarks/omnidocbench/evaluate.sh runs/example --check-only
./benchmarks/omnidocbench/evaluate.sh runs/example
python3 scripts/score.py runs/example/result
~~~

Alternatively, invoke the official Docker container directly with your `GT`, predictions directory, and output directory:

~~~bash
docker run --rm \
  --entrypoint bash \
  -v "$GT":/workspace/gt/your_gt.json:ro \
  -v "$PWD/runs/example/predictions":/workspace/data_md/predictions:ro \
  -v "$PWD/runs/example/result":/workspace/result \
  -v "$PWD/config/evaluation.yaml":/workspace/configs/custom.yaml:ro \
  ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204 \
  -c 'python pdf_validation.py --config configs/custom.yaml'
~~~

The wrapper scripts verify prediction coverage against `OmniDocBench.json`, include blank predictions in scoring, and independently recompute scores from page-level data to check for matching fallbacks and unexpected counts. In `runs/example/score.json`, `text_edit` is the raw normalized edit distance and `TEDS_S` is the table structure score out of 100.
