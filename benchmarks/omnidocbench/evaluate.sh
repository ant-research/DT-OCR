#!/usr/bin/env bash
# dtocr-1.0 · official OmniDocBench 1.6.0 Docker evaluator, with an independent cross-check.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 || ( $# -eq 2 && $2 != --check-only ) ]];then
    echo 'Usage: ./benchmarks/omnidocbench/evaluate.sh RUN [--check-only]' >&2
    exit 2
fi
here=$(cd "$(dirname "$0")/../.." && pwd)
config="$here/config/evaluation.yaml"
gt=$(realpath "${GT:-$HOME/.cache/modelscope/hub/datasets/OpenDataLab/OmniDocBench/OmniDocBench.json}")
image=${EVALUATION_IMAGE:-ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204}
echo "a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496  $gt" | sha256sum -c -
cd "$1"
coverage=$(python3 "$here/scripts/check_ocr_predictions.py" --gt "$gt" --predictions predictions --count 1651)
echo "Verified dtocr-1.0 inputs and all 1651 predictions"
if [[ $# == 2 ]];then exit 0;fi
if [[ -e result || -e score.json || -e eval.done ]];then
    echo "Output already exists. Use a separate directory with predictions/." >&2
    exit 1
fi
mkdir result
printf '%s\n' "$coverage" >coverage-gt.json
cp "$config" result/evaluation.yaml
echo "$image" >image.id
date -Is >eval.started
docker run --rm --name "dtocr-1.0-$$-$(date +%s)" --network none --entrypoint bash -w /workspace \
    -v "$gt":/workspace/gt/your_gt.json:ro \
    -v "$PWD/predictions":/workspace/data_md/predictions:ro \
    -v "$PWD/result":/workspace/result \
    -v "$config":/workspace/configs/custom.yaml:ro \
    "$image" -ec 'exec python pdf_validation.py --config configs/custom.yaml' \
    2>&1 | tee eval.log
python3 "$here/scripts/score.py" result >score.tmp
mv score.tmp score.json
cat score.json
date -Is >eval.done
