#!/usr/bin/env bash
# Fetch only the three pinned files. The destination must be new.
set -euo pipefail
if [[ $# != 1 || -e $1 || -L $1 ]]; then
    echo 'Usage: scripts/download_layout.sh NEW_DIRECTORY' >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/.." && pwd)
files=(inference.yml inference.json inference.pdiparams)
source_url=${DTOCR_LAYOUT_ARCHIVE:-https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PP-DocLayoutV4_infer.tar}
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
case "$source_url" in
    https://*|http://*) curl -fL --retry 3 "$source_url" -o "$tmp/model.tar" ;;
    *) cp -- "$source_url" "$tmp/model.tar" ;;
esac
tar -tf "$tmp/model.tar" > "$tmp/paths"
for file in "${files[@]}"; do
    entry=$(awk -F/ -v name="$file" '$NF==name {print}' "$tmp/paths")
    if [[ -z "$entry" || "$entry" == *$'\n'* ]]; then
        echo "Expected exactly one $file in the layout archive." >&2
        exit 1
    fi
    tar -xOf "$tmp/model.tar" -- "$entry" > "$tmp/$file"
done
mkdir -- "$1"
for file in "${files[@]}"; do cp -- "$tmp/$file" "$1/$file"; done
