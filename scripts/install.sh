#!/usr/bin/env bash
# Keep the layout/client environment and GPU vLLM runtime in separate project-local venvs.
# Installs paddlepaddle-gpu==3.3.0 (CUDA 12.6+) by default for ~10x faster layout detection.
# Set DTOCR_PADDLE_GPU=0 to keep CPU-only PaddlePaddle.
set -euo pipefail
cd "$(dirname "$0")/.."

for env_dir in .venv assets/vllm; do
    if [[ ! -e "$env_dir" ]]; then
        python3.10 -m venv "$env_dir"
    fi
    if [[ ! -f "$env_dir/pyvenv.cfg" ]] ||
        ! "$env_dir/bin/python" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 10))'; then
        echo "Expected a Python 3.10 virtual environment at $env_dir. Move it aside and retry." >&2
        exit 1
    fi
done

export PATH="$PWD/.venv/bin:$PATH"
if ! command -v uv >/dev/null; then
    .venv/bin/python -m pip install uv
fi

uv pip install --python .venv/bin/python -e '.[all]'
if [[ "${DTOCR_PADDLE_GPU:-1}" == "1" ]]; then
    paddle_index="${DTOCR_PADDLE_INDEX_URL:-https://www.paddlepaddle.org.cn/packages/stable/cu126/}"
    extra_index="${PIP_INDEX_URL:-https://pypi.org/simple}"
    uv pip uninstall --python .venv/bin/python paddlepaddle
    uv pip install --python .venv/bin/python "paddlepaddle-gpu==3.3.0" \
        --index-url "$paddle_index" --extra-index-url "$extra_index" --index-strategy unsafe-best-match
fi
uv pip install --python assets/vllm/bin/python -r requirements.txt \
    --overrides benchmarks/omnidocbench/transformers.txt
.venv/bin/dtocr --version
