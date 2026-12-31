# 部署 DT-OCR-1.0

[首页](../README_zh-CN.md) · [English](../README.md) · [模型卡](../MODEL_CARD.md) · [OmniDocBench](../benchmarks/omnidocbench/README_zh-CN.md)

本机单卡部署请按[快速开始](../README_zh-CN.md#快速开始)运行。已有 vLLM 服务时，只需执行下面第 1–3 节。整页解析推荐在 GPU 上运行版面检测（`paddlepaddle-gpu==3.3.0`，速度较 CPU 8 进程快约 10 倍，峰值显存约 2.8 GB），无 GPU 时自动回退到 CPU，再由 GPU vLLM 服务识别各区域。

快速开始使用 Linux x86_64、Python 3.10（含 `venv` 和 `pip`）和兼容 CUDA 12.8 的 NVIDIA 驱动。请准备 Bash、`curl`、`tar` 和 `sha256sum`（安装 `assets/vllm/` 后会自动优先使用 `hf` CLI 下载权重）。精简版 Debian 还需安装 `libgomp1 libgl1 libglib2.0-0`。

## 1. 安装客户端

在仓库根目录运行。推荐 Linux x86_64。整页模式需要 PaddlePaddle（**推荐安装 GPU 版** `paddlepaddle-gpu==3.3.0`）、PaddleX 及 OpenCV 动态库。Debian 的系统依赖可参考 [Dockerfile](../Dockerfile)。

~~~bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[all]'

# 推荐：切换为 GPU 版 PaddlePaddle（CUDA 12.6+），版面检测速度约 12.8 pages/s（快约 10 倍）
python -m pip uninstall -y paddlepaddle
python -m pip install "paddlepaddle-gpu==3.3.0" \
  -i https://www.paddlepaddle.org.cn/packages/stable/cu126/ \
  --extra-index-url https://pypi.org/simple
dtocr --version
~~~

| 安装目标 | 命令 |
|---|---|
| 裁图 CLI、Python | `python -m pip install -e .` |
| 含版面识别（默认 CPU，建议按上方命令换装 GPU 版） | `python -m pip install -e '.[layout]'` |
| 裁图 HTTP 服务 | `python -m pip install -e '.[serve]'` |
| 全部客户端能力 | `python -m pip install -e '.[all]'` |

`dtocr` 默认 `layout_device=auto`：装有 `paddlepaddle-gpu` 且存在可用 GPU 时自动走 `gpu:0`，否则无缝回退 `cpu`；也可通过 `--layout-device gpu:0` / `cpu` 或 `DTOCR_LAYOUT_DEVICE` 显式指定。

GPU 识别服务使用独立 Python 环境（`assets/vllm/`）。已有 wheel 时可以用 `python -m pip install 'dist/dtocr-1.0.0-py3-none-any.whl[all]'`。权重、脚本和示例在 wheel 之外。

## 2. 准备模型文件

[模型下载](download.md)提供两个模型的下载命令和单独下载识别权重的方法。

| 模型 | 用途 | 下载地址 |
|---|---|---|
| DT-OCR-1.0 | 内容识别 | [Hugging Face (`inclusionAI/DT-OCR-1.0`)](https://huggingface.co/inclusionAI/DT-OCR-1.0) |
| PP-DocLayoutV4 | 版面检测 | [百度官方下载](https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PP-DocLayoutV4_infer.tar) · [官方文档](https://www.paddleocr.ai/latest/version3.x/module_usage/layout_analysis.html) |

自行部署时，`bash scripts/download_models.sh` 将识别权重和版面模型分别放到 `weights/` 和 `assets/layout/`。已有权重目录包含完整模型文件时直接复用，不覆盖原文件。

默认从 Hugging Face 仓库 `inclusionAI/DT-OCR-1.0` 下载识别权重（若环境内已安装 `hf` CLI 则自动优先调用，否则回退至 `curl`；支持 `HF_ENDPOINT`、`HF_TOKEN` 和 `DTOCR_WEIGHTS_REVISION`）。也可将 `DTOCR_WEIGHTS_SOURCE` 设为其他 Hugging Face 仓库 ID、HTTPS 地址或本地权重目录，将 `DTOCR_LAYOUT_ARCHIVE` 设为本地归档或 HTTPS 地址。使用 `.tar.zst` 时需要 `zstd`。

接入已有服务时，整页解析只需下载 PP-DocLayoutV4。已有版面模型或只识别裁图时可跳过。

~~~bash
mkdir -p assets
bash scripts/download_layout.sh assets/layout
~~~

## 3. 接入已有服务

整页解析需要设置本机版面模型目录。只处理裁图时，跳过版面模型的准备和校验，执行 `dtocr doctor --crops-only` 即可。

~~~bash
export DTOCR_VLLM_URL=http://127.0.0.1:8000/v1
export DTOCR_MODEL=dtocr-1.0
export DTOCR_LAYOUT_MODEL="$PWD/assets/layout"
test -s "$DTOCR_LAYOUT_MODEL/inference.yml"
test -s "$DTOCR_LAYOUT_MODEL/inference.json"
test -s "$DTOCR_LAYOUT_MODEL/inference.pdiparams"
dtocr doctor
~~~

- 服务需支持 OpenAI 风格的 `/v1/models`、多模态 `/v1/chat/completions`、图像 data URL 和 vLLM 解码扩展。检查会校验服务声明的模型名。单凭此名无法证明后端权重的身份。
- 如需鉴权，由部署环境注入 `DTOCR_API_KEY`。客户端直连配置的服务，忽略系统 HTTP 代理。选用获准处理文档的服务，跨机连接请使用受保护的网络或 SSH 隧道。

## 4. 自行启动识别服务

运行 `bash scripts/install.sh` 会将客户端安装到 `.venv/`（默认自动换装推荐的 `paddlepaddle-gpu==3.3.0`，如仅需 CPU 版面检测可设 `DTOCR_PADDLE_GPU=0`），将 vLLM 安装到独立的 `assets/vllm/`。脚本通过 uv 的 `--overrides` 为 [GPU 依赖](../requirements.txt)指定[推理版本](../benchmarks/omnidocbench/transformers.txt)（Transformers 5.9.0 和 mistral_common 1.10.0）。两个目录都可复用已有的 Python 3.10 虚拟环境。

~~~bash
bash scripts/install.sh &&
bash scripts/download_models.sh &&
bash scripts/start.sh
~~~

默认使用 GPU 0、端口 8000 和仓库下的 `weights/`。首次启动和首次解析可能需要等待 GPU 算子编译。已有模型目录时，可跳过下载，用以下命令替换启动命令。使用已有 vLLM 环境时，将 `VLM_PYTHON` 设为其 Python 可执行文件的绝对路径。

~~~bash
bash scripts/start.sh --model /path/to/weights --gpus 0,2 --port 8000
~~~

vLLM 使用 `--trust-remote-code`，请使用可信且独立的模型目录。每个副本占用一张卡，TP=1，`--gpu-memory-utilization 0.85`，`--max-num-seqs 2048`，默认 `VLLM_BATCH_INVARIANT=0`，监听 127.0.0.1。GPU 版面检测峰值显存约 2.8 GB，在 80 GB 卡上可直接与 vLLM 同卡共存；在 16–24 GB 小显存卡上同卡运行时，建议降低 vLLM 显存占比或通过 `--layout-device cpu` 切回 CPU。启动前检查设备和端口。出现 `DTOCR_VLLM_URL=...` 后，在客户端终端导出该值。Ctrl+C 停止本次拉起的所有副本，日志保存在 `runs/backend-*/vllm/`。

客户端默认每个 VLM 端点最多同时发出 64 个区域请求。实际并发受每批区域数和后端容量限制。选择 GPU 0、2，起始端口 8000 时，若希望两个端点合计最多 64 个请求，可将每个端点设置为 32。

~~~bash
export DTOCR_VLLM_URL=http://127.0.0.1:8000/v1,http://127.0.0.1:8001/v1
dtocr doctor
dtocr parse document.pdf --concurrency 32 -o output/dual
~~~

OmniDocBench 评测还会固定原图顺序、版面检测参数、区域序号分卡与版本。使用[完整复现流程](../benchmarks/omnidocbench/README_zh-CN.md)获得同口径分数。

## 5. Docker

[镜像](../Dockerfile)包含 CPU 版面检测和 HTTP 服务。启动前在宿主机准备上述模型目录和 vLLM 服务。以下示例使用 Linux host 网络，API 仅监听宿主机的回环地址。只读挂载版面目录，确保 UID 10001 能读取文件。镜像构建时不会复制权重、预测或工作目录。

~~~bash
docker build -t dtocr:1.0.0-sdk .
docker run --rm --network host \
  -v "$DTOCR_LAYOUT_MODEL:/models/layout:ro" -e DTOCR_LAYOUT_MODEL=/models/layout \
  -e DTOCR_VLLM_URL \
  dtocr:1.0.0-sdk serve --host 127.0.0.1 --port 8080
~~~

如需指定包镜像，构建时支持 `--build-arg PIP_INDEX_URL=...` 和 `--build-arg DEBIAN_MIRROR=...`。后者为含 `/debian` 及 `/debian-security` 的源站。若后端位于容器外且使用 Docker 桥接网络，127.0.0.1 只会指向容器自身，请配置能从容器访问的后端地址。容器默认命令监听 0.0.0.0，桥接时建议仅发布 `-p 127.0.0.1:8080:8080`。

## 6. 高吞吐部署（HPS 模式）

面向高并发整页批量解析（单张 80 GB GPU 可达峰值吞吐），请使用内置的 [HPS 部署方案](../hps/README.md)。HPS 通过 `vLLM 0.33.0` + 8 实例 Triton（PaddleX HPS 镜像）+ 4 进程 HTTP 网关实现流水线并发：

~~~bash
bash scripts/download_models.sh
GPU=0 bash hps/serve.sh

# 客户端调用（无需本地安装 Paddle/vLLM）
dtocr doctor --backend hps
dtocr parse /path/to/pdfs_or_images --backend hps --concurrency 160 --documents 8 -o output
~~~

首次部署需按 [hps/README.md](../hps/README.md) 建立 `hps/.vlm` 与 `hps/.gateway` 独立环境；如已有独立 vLLM 服务（保留 `--chat-template-content-format string`），可使用 `bash hps/serve.sh --existing-vllm` 对接。

### 常见问题

| 现象 | 检查方法 |
|---|---|
| `doctor` 找不到模型 | 检查 `/v1/models` 返回的 `id` 及 `DTOCR_MODEL` |
| `/health` 正常，`/ready` 返回 503 | 检查所有副本、模型挂载和文件权限，首次加载可能较慢 |
| `/ready` 返回 `document=false` | 服务未配置版面模型，可调用 `/recognize`。配置后重启即可解析整页 |
| 中文在 PDF 中显示为空白 | 检查 PDF 是否内嵌字体、渲染环境是否有相应字体。先查看标注图中的原始像素 |
| 目标目录已经存在 | 指定新目录，或对相同输入和参数使用 `--skip-existing` |

[HTTP API](api.md) · [输入输出](usage.md)
