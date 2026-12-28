#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 1 || -e $1 || -L $1 ]]; then
    echo 'Usage: bash scripts/download_weights.sh NEW_WEIGHTS_FOLDER' >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/.." && pwd)
src=${DTOCR_WEIGHTS_SOURCE:-inclusionAI/DT-OCR-1.0}
rev=${DTOCR_WEIGHTS_REVISION:-main}
hf_endpoint=${HF_ENDPOINT:-https://huggingface.co}
files=(
    chat_template.jinja
    config.json
    generation_config.json
    model.safetensors
    processor_config.json
    tokenizer.json
    tokenizer_config.json
)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT

download_url() {
    local url=$1 dest=$2
    local -a curl_args=(-fL --retry 3)
    if [[ -n "${HF_TOKEN:-}" ]]; then
        curl_args+=(-H "Authorization: Bearer ${HF_TOKEN}")
    fi
    curl "${curl_args[@]}" "$url" -o "$dest"
}

find_hf_cli() {
    if [[ -x "$root/assets/vllm/bin/hf" ]]; then
        printf '%s\n' "$root/assets/vllm/bin/hf"
    elif [[ -x "$root/.venv/bin/hf" ]]; then
        printf '%s\n' "$root/.venv/bin/hf"
    elif command -v hf >/dev/null 2>&1; then
        command -v hf
    fi
}

if [[ -d "$src" ]]; then
    for file in "${files[@]}"; do
        cp -- "${src%/}/$file" "$tmp/$file"
    done
elif [[ "$src" == https://* || "$src" == http://* ]]; then
    base="${src%/}"
    if [[ "$base" != */resolve/* && "$base" =~ ^https?://[^/]+/[^/]+/[^/]+$ ]]; then
        base="$base/resolve/$rev"
    fi
    for file in "${files[@]}"; do
        download_url "$base/$file" "$tmp/$file"
    done
else
    hf_bin=$(find_hf_cli || true)
    if [[ -n "$hf_bin" ]]; then
        "$hf_bin" download "$src" "${files[@]}" --revision "$rev" --local-dir "$tmp"
    else
        for file in "${files[@]}"; do
            download_url "${hf_endpoint%/}/${src%/}/resolve/$rev/$file" "$tmp/$file"
        done
    fi
fi

for name in "${files[@]}"; do
    test -s "$tmp/$name" || { echo "Missing downloaded weight file: $name" >&2; exit 1; }
done
mkdir -p "$1"
for file in "${files[@]}"; do mv -- "$tmp/$file" "$1/$file"; done
