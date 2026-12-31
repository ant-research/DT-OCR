# DT-OCR-1.0 HPS High-Throughput Serving / 高吞吐加速部署

[English](../README.md) · [简体中文](../README_zh-CN.md) · [Deployment](../docs/deployment.md)

HPS (PaddleX High Stability Serving) 是面向**高并发整页批量解析**的加速部署模式，采用 `HTTP 网关 (4 workers)` → `Triton Python Backend (8 GPU 实例, 动态批处理)` → `vLLM 0.33.0` 三层流水线，复用与原生模式一致的 PP-DocLayoutV4 检测、裁剪、提示词与后处理逻辑。

## 环境要求

- Linux x86_64，单张 **80 GB 级 NVIDIA GPU**（如 A100 / A800 / H20）
- Docker 与 NVIDIA Container Toolkit
- 兼容 CUDA 13 的驱动（默认拉起 `vllm==0.33.0`）；如驱动最高支持 CUDA 12.8/12.9，请使用 `--existing-vllm` 对接兼容 CUDA 12 的 vLLM 服务

## 1. 下载模型权重

从仓库根目录拉取 Hugging Face 上的 [`inclusionAI/DT-OCR-1.0`](https://huggingface.co/inclusionAI/DT-OCR-1.0) 与 `PP-DocLayoutV4`（默认保存到 `weights/` 和 `assets/layout/`）：

```bash
bash scripts/download_models.sh
```

## 2. 准备独立服务端环境并启动

vLLM 与网关使用独立虚拟环境，Triton 容器内自带 PaddlePaddle-GPU 与 PaddleX，客户端无需本地安装 Paddle/vLLM：

```bash
# 仅首次准备服务端虚拟环境
python3.12 -m venv hps/.vlm
hps/.vlm/bin/python -m pip install \
  vllm==0.33.0 torch==2.14.0 torchvision==0.29.0 triton==3.8.0 transformers==5.20.2

python3.10 -m venv hps/.gateway
hps/.gateway/bin/python -m pip install -r hps/gateway-requirements.txt

# 校验模型目录并启动单卡 HPS 服务（默认监听 http://127.0.0.1:39725）
bash hps/serve.sh --check
GPU=0 bash hps/serve.sh
```

如已独立启动 vLLM 服务（**务必保留 `--chat-template-content-format string`**），可用 `--existing-vllm` 仅启动 Triton + 网关：

```bash
DTOCR_VLLM_URL=http://<docker-bridge-ip>:39721/v1 GPU=0 bash hps/serve.sh --existing-vllm
```

> 网关不内置鉴权，默认仅监听 `127.0.0.1:39725`，请在受信任网络或 SSH 隧道中使用。

## 3. 客户端调用（CLI 与 Python SDK）

客户端环境只需安装基础包（`python -m pip install -e .`）：

```bash
# 健康检查
dtocr doctor --backend hps

# 高并发批量解析 PDF / 图片目录
dtocr parse /path/to/pdfs_or_images --backend hps --concurrency 160 --documents 8 -o output
```

Python SDK 批量调用已渲染好的单页图片：

```python
from pathlib import Path
from dtocr import HPSClient

with HPSClient(url="http://127.0.0.1:39725", concurrency=160) as client:
    client.check_ready()
    doc = client.parse("report.pdf")
    doc.save("output/report")

    paths = sorted(Path("images").glob("*.png"))
    pages = client.batch(paths)
```

## 复现峰值吞吐要点

- **整批高并发提交**：通过目录/多页 PDF 配合 `--concurrency 160 --documents 8` 或 `HPSClient(concurrency=160).batch(paths)` 批量提交，避免在循环中逐页串行调用。
- **先预热再计时**：首次推理会触发 CUDA Graph / 算子与显存预热，正式测速前先提交 20–50 页预热，再统计后续全量耗时。
- **与原生模式差异**：HPS 面向高并发整页解析，默认关闭纠错重试以保证峰值吞吐（如需开启请设 `DTOCR_RETRIES=1`）；若需要单裁图识别、`--visualize`、`--skip-existing` 或 `--no-page-rules`，请使用默认 `native` 模式。

## 常用环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `GPU` | `0` | 绑定的 GPU 序号 |
| `WEIGHTS` | `weights` | 识别模型权重目录 |
| `DTOCR_LAYOUT_MODEL` | `assets/layout` | PP-DocLayoutV4 版面模型目录 |
| `DTOCR_MODEL` | `dtocr-1.0` | vLLM 对外暴露的模型名 |
| `DTOCR_RETRIES` | `0` | 是否开启语法/重复纠错重试（`0` 关闭，`1` 开启） |
| `DTOCR_LAYOUT_DEVICE` | `gpu:0` | 版面检测设备（`gpu:0` 或 `cpu`） |
| `HPS_MAX_CONCURRENT_INFERENCE_REQUESTS` | `160` | 网关并发请求上限 |
| `HPS_INFERENCE_TIMEOUT` | `600` | 单页推理超时（秒） |
| `HPS_MAX_BODY_MB` | `64` | 单请求最大体量（MiB） |
