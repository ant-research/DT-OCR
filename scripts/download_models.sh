#!/usr/bin/env bash
# Prepare both models for the local quick start. Never replace existing files.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
export DTOCR_WEIGHTS_SOURCE="${DTOCR_WEIGHTS_SOURCE:-inclusionAI/DT-OCR-1.0}"

prepare_model() {
    local model=$1 target=$2
    if [[ -e "$target" || -L "$target" ]]; then
        if [[ $model == weights ]] && [[ ! -s "$target/model.safetensors" || ! -s "$target/config.json" ]]; then
            echo "Incomplete $target weights. Move the directory aside and retry." >&2
            exit 1
        fi
        echo "Reusing $target"
    else
        bash "scripts/download_$model.sh" "$target"
    fi
}

prepare_model weights weights
mkdir -p assets
prepare_model layout assets/layout
