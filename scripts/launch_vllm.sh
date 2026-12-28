#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
export PYTHONPATH="$root/src${PYTHONPATH:+:$PYTHONPATH}"
export CUDA_DEVICE_ORDER=PCI_BUS_ID VLLM_NO_USAGE_STATS=1
export VLLM_BATCH_INVARIANT="${VLLM_BATCH_INVARIANT:-0}"
if [[ -n "${VLM_PYTHON:-}" ]]; then export PATH="$(dirname "$VLM_PYTHON"):$PATH"; fi
exec "${VLM_PYTHON:-python3}" -u -m dtocr.backend.launcher "$@"
