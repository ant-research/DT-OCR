#!/usr/bin/env bash
# Launch the single-GPU HPS high-throughput serving stack (vLLM + Triton + HTTP Gateway).
set -euo pipefail
umask 077

root=$(cd "$(dirname "$0")" && pwd)
dt=$(realpath -e "${DTOCR_ROOT:-$root/..}")
layout=$(realpath -e "${DTOCR_LAYOUT_MODEL:-$dt/assets/layout}")
weights=${WEIGHTS:-$dt/weights}
mode=${1:-start}
case "$mode" in
    start|--check|--existing-vllm) ;;
    *) echo "Usage: bash hps/serve.sh [start|--check|--existing-vllm]" >&2; exit 2 ;;
esac

export DTOCR_MODEL=${DTOCR_MODEL:-dtocr-1.0}
export DTOCR_RETRIES=${DTOCR_RETRIES:-0}
export DTOCR_LAYOUT_DEVICE=${DTOCR_LAYOUT_DEVICE:-gpu:0}
[[ $DTOCR_LAYOUT_DEVICE == gpu:0 || $DTOCR_LAYOUT_DEVICE == cpu ]] || {
    echo "DTOCR_LAYOUT_DEVICE must be gpu:0 or cpu" >&2
    exit 2
}
[[ $DTOCR_RETRIES == 0 || $DTOCR_RETRIES == 1 ]] || {
    echo "DTOCR_RETRIES must be 0 or 1" >&2
    exit 2
}

export PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
export NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
unset PYTHONPATH CUDA_HOME

test -f "$dt/src/dtocr/pipeline.py"
test -f "$dt/src/dtocr_speed/engine.py"
for file in inference.yml inference.json inference.pdiparams; do
    test -s "$layout/$file" || { echo "Missing layout file: $layout/$file" >&2; exit 1; }
done
if [[ $mode != --existing-vllm ]]; then
    weights=$(realpath -e "$weights")
    test -s "$weights/config.json" || { echo "Missing model config: $weights/config.json" >&2; exit 1; }
fi
echo "DT-OCR sources and model directories checked"
if [[ $mode == --check ]]; then exit 0; fi

# Keep Triton off the host network; it reaches host vLLM via the Docker bridge gateway.
bridge=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')
[[ $bridge =~ ^[0-9.]+$ ]] || { echo "Expected an IPv4 Docker bridge" >&2; exit 1; }
export DTOCR_VLLM_URL=${DTOCR_VLLM_URL:-http://$bridge:39721/v1}

gpu=${GPU:-0}
gw_py=${GW_PY:-$root/.gateway/bin/python}
vlm_py=${VLM_PY:-$root/.vlm/bin/python}
image=${HPS_IMAGE:-ccr-2vdh3abv-pub.cnc.bj.baidubce.com/paddlex/hps@sha256:683f6f35a0ca16ac2ddac1db9db62814a5d85051451c017d00dc6b7b1e2da302}

uuid=$(nvidia-smi -i "$gpu" --query-gpu=uuid --format=csv,noheader)
[[ $uuid =~ ^GPU-[0-9a-fA-F-]+$ ]] || { echo "Unable to resolve GPU $gpu UUID" >&2; exit 1; }

if [[ $mode == start ]]; then
    busy=$(nvidia-smi -i "$uuid" --query-compute-apps=pid --format=csv,noheader)
    [[ -z "$busy" ]] || { echo "Choose an idle GPU for the single-GPU HPS profile" >&2; exit 1; }
    "$vlm_py" - <<'PY'
from importlib.metadata import version
ver = version("vllm")
base = ver.split("+")[0]
if base != "0.33.0":
    print(f"Warning: recommended vLLM is 0.33.0, found {ver}", flush=True)
PY
fi

"$gw_py" - "$mode" "$bridge" <<'PY'
import socket, sys, uvicorn, aiohttp, fastapi
from tritonclient.grpc import aio
for port in range(39721 if sys.argv[1] == "start" else 39722, 39726):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((sys.argv[2] if port == 39721 else "127.0.0.1", port))
PY

docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
logs=$(mktemp -d "${TMPDIR:-/tmp}/dtocr-hps.XXXXXXXX")
echo "Logs in $logs"

# Stage read-only deployment inputs under a private 0700 parent.
stage="$logs/mounts"
mkdir -p "$stage/layout" "$stage/code"
for file in inference.yml inference.json inference.pdiparams; do
    install -m 0444 "$layout/$file" "$stage/layout/$file"
done
cp -R "$root/model_repo" "$stage/models"
cp -R "$dt/src/dtocr" "$dt/src/dtocr_speed" "$stage/code/"
chmod -R a+rX "$stage"/{code,layout,models}

vp= gp= cid=
cleanup() {
    trap - EXIT INT TERM
    if [[ -n "$gp" ]]; then kill -TERM "$gp" 2>/dev/null || true; wait "$gp" || true; fi
    if [[ -n "$cid" ]]; then
        docker stop "$cid" >/dev/null || true
        docker logs "$cid" >"$logs/triton.log" 2>&1 || true
        docker rm "$cid" >/dev/null || true
    fi
    if [[ -n "$vp" ]]; then kill -TERM "$vp" 2>/dev/null || true; wait "$vp" || true; fi
    rm -rf -- "$stage"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

ready() {
    for ((i=0; i<600; ++i)); do
        if [[ -n "$vp" ]]; then kill -0 "$vp" 2>/dev/null || break; fi
        if [[ -n "$gp" ]]; then kill -0 "$gp" 2>/dev/null || break; fi
        if [[ -n "$cid" ]]; then docker inspect -f '{{.State.Running}}' "$cid" | grep -qx true || break; fi
        if curl --noproxy '*' -sf --max-time 6 "http://${2:-127.0.0.1}:$1" >/dev/null; then return 0; fi
        sleep 2
    done
    echo "Startup failed at $1, see $logs" >&2
    return 1
}

export CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES="$uuid"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=2
if [[ $mode == start ]]; then
    export VLLM_HOST_IP=127.0.0.1 VLLM_NO_USAGE_STATS=1 HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
    PATH="$(dirname "$vlm_py"):$PATH" "$vlm_py" -B -m vllm.entrypoints.cli.main serve "$weights" \
        --served-model-name "$DTOCR_MODEL" --host "$bridge" --port 39721 \
        --tensor-parallel-size 1 --trust-remote-code --max-model-len 32768 \
        --chat-template-content-format string --api-server-count 2 --prefill-schedule-interval 8 \
        --trust-request-mm-kwargs --no-enable-prefix-caching --mm-processor-cache-gb 0 \
        --max-num-batched-tokens 8192 --max-num-seqs 2048 --max-cudagraph-capture-size 512 \
        --kv-cache-memory-bytes 21474836480 --disable-uvicorn-access-log >"$logs/vllm.log" 2>&1 &
    vp=$!
    ready 39721/v1/models "$bridge"
else
    curl --noproxy '*' -fsS --max-time 5 "$DTOCR_VLLM_URL/models" >/dev/null
fi

cid=$(docker run --detach --network bridge --gpus "device=$uuid" --shm-size 8g \
    -e LANG=C.UTF-8 \
    -p 127.0.0.1:39722:39722 -p 127.0.0.1:39723:39723 -p 127.0.0.1:39724:39724 \
    -v "$stage/models:/models:ro" -v "$stage/code:/code:ro" -v "$stage/layout:/layout:ro" \
    -e PYTHONPATH=/code:/paddlex/py310/lib/python3.10/site-packages \
    -e DTOCR_MODEL -e DTOCR_VLLM_URL -e DTOCR_RETRIES -e DTOCR_LAYOUT_DEVICE -e CUDA_VISIBLE_DEVICES -e CUDA_DEVICE_ORDER \
    -e PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True -e OMP_NUM_THREADS -e OPENBLAS_NUM_THREADS \
    -e FLAGS_allocator_strategy=auto_growth -e FLAGS_fraction_of_gpu_memory_to_use=0.05 \
    --entrypoint /opt/tritonserver/bin/tritonserver "$image" --model-repository=/models \
    --backend-config=python,shm-default-byte-size=104857600,shm-growth-byte-size=10485760 \
    --http-port=39722 --grpc-port=39723 --metrics-port=39724)
echo "$cid" >"$logs/triton.cid"
ready 39722/v2/models/layout-parsing/ready

OMP_NUM_THREADS=1 PYTHONPATH="$dt/src" "$gw_py" -B -m uvicorn dtocr_speed.gateway:app \
    --host 127.0.0.1 --port 39725 --workers 4 --no-access-log >"$logs/gateway.log" 2>&1 &
gp=$!
ready 39725/health/ready

echo "HPS ready at http://127.0.0.1:39725 (Ctrl-C to stop)"
while kill -0 "$gp" 2>/dev/null; do
    if [[ -n "$vp" ]]; then kill -0 "$vp" || exit 1; fi
    docker inspect -f '{{.State.Running}}' "$cid" | grep -qx true || exit 1
    sleep 5
done
exit 1
