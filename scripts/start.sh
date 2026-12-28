#!/usr/bin/env bash
# Use the same default model ID and port as the CLI and SDK.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
export VLM_PYTHON="${VLM_PYTHON:-$root/assets/vllm/bin/python}"
if [[ ! -x "$VLM_PYTHON" ]]; then
    echo "Missing $VLM_PYTHON. Run bash scripts/install.sh first." >&2
    exit 1
fi
exec bash "$root/scripts/launch_vllm.sh" --model "$root/weights" "$@"
