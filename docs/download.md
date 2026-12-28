# 模型下载 · Model downloads

| 模型 · Model | 下载方式 · Download | 保存目录 · Destination |
|---|---|---|
| DT-OCR-1.0 | [Hugging Face (`inclusionAI/DT-OCR-1.0`)](https://huggingface.co/inclusionAI/DT-OCR-1.0) | `weights/` |
| PP-DocLayoutV4 | [官方下载 · Download TAR](https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PP-DocLayoutV4_infer.tar) | `assets/layout/` |

在仓库根目录运行以下命令，从 Hugging Face 和百度官方地址下载并校验两个模型。

Run this command from the repository root to download and verify both models from Hugging Face and PaddleOCR.

~~~bash
bash scripts/download_models.sh
~~~

## DT-OCR-1.0

识别权重托管于 Hugging Face：[inclusionAI/DT-OCR-1.0](https://huggingface.co/inclusionAI/DT-OCR-1.0)。只下载识别权重时，在仓库根目录运行以下命令，目标目录 `weights/` 须尚未创建。

The recognition weights are hosted on Hugging Face at [inclusionAI/DT-OCR-1.0](https://huggingface.co/inclusionAI/DT-OCR-1.0). To download only the recognition model, run this command from the repository root before creating `weights/`.

~~~bash
bash scripts/download_weights.sh weights
~~~

也可以直接使用 Hugging Face CLI 下载全部权重文件，或通过环境变量指定镜像站（`HF_ENDPOINT`）、访问令牌（`HF_TOKEN`）或本地权重目录（`DTOCR_WEIGHTS_SOURCE`）：

You can also download the checkpoint directly with the Hugging Face CLI, or override the endpoint (`HF_ENDPOINT`), token (`HF_TOKEN`), or source (`DTOCR_WEIGHTS_SOURCE`, accepting a Hugging Face repo ID, HTTPS URL, or local directory):

~~~bash
# 使用 Hugging Face CLI 直接下载 · Direct download via hf CLI
hf download inclusionAI/DT-OCR-1.0 --local-dir weights

# 或通过本地目录复制 · Or copy from an existing local directory
DTOCR_WEIGHTS_SOURCE=/path/to/dt-ocr-1.0 bash scripts/download_weights.sh weights
~~~

[中文快速开始](../README_zh-CN.md#快速开始) · [Quick start](../README.md#quick-start)
