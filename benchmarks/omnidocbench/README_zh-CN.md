# OmniDocBench v1.6

[English](README.md) · **简体中文** · [评分配置](../../config/evaluation.yaml)

| Model | Overall ↑ | Text Edit ↓ | Formula CDM ↑ | Table TEDS ↑ | Table TEDS-S ↑ |
|:---|---:|---:|---:|---:|---:|
| DT-OCR-1.0 | 97.83 | 0.0251 | 98.90 | 97.11 | 98.75 |

[对比图](../../docs/assets/omnidocbench-v1.6-comparison.png)中的文本得分为 97.49，换算为 Text Edit 约为 0.0251。

## 指标说明

- **Text Edit ↓** 为文本归一化编辑距离，直接读取官方 `text_block.all.Edit_dist.ALL_page_avg`。取值范围为 0 到 1，越低越好，表中保留四位小数。
- **Formula CDM ↑** 衡量公式相似度。
- **Table TEDS ↑** 同时衡量表格结构和单元格内容的相似度。
- **Table TEDS-S ↑** 只比较表格结构，取自 `TEDS_structure_only`，不计入 Overall。
- **Overall ↑** 沿用官方综合分。评分器将文本相似度、公式 CDM 和表格 TEDS 等权平均后换算为百分制。文本相似度仅用于计算综合分。

除 Text Edit 外的四项按百分制显示，越高越好，保留两位小数。公式和表格指标先在页内聚合，再按各自的有效页取平均。

## 复现准备

### 下载评测图片和标注

[Hugging Face 数据集](https://huggingface.co/datasets/opendatalab/OmniDocBench) · [查看 1,651 张原图](https://huggingface.co/datasets/opendatalab/OmniDocBench/tree/aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec/images) · [下载标注 OmniDocBench.json](https://huggingface.co/datasets/opendatalab/OmniDocBench/resolve/aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec/OmniDocBench.json?download=true)

安装 [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/en/guides/cli) 后，运行以下命令下载对应版本的数据集：

~~~bash
DATA_DIR="$HOME/datasets/OmniDocBench"
REVISION=aa1ee96d106dbe53d0ae59474d75c6e6d9b53fec

hf download opendatalab/OmniDocBench --repo-type dataset --revision "$REVISION" --local-dir "$DATA_DIR" --include 'images/*'
export IMAGES="$DATA_DIR/images"

hf download opendatalab/OmniDocBench OmniDocBench.json --repo-type dataset --revision "$REVISION" --local-dir "$DATA_DIR"
export GT="$DATA_DIR/OmniDocBench.json"
~~~

### 准备推理和评分环境

以下命令从仓库根目录运行，每次运行使用新的输出目录。

1. 将 `IMAGES` 设为原图目录（1,651 页）的绝对路径，`GT` 设为 `OmniDocBench.json` 的绝对路径。`predict.py` 按文件名顺序读取原图，调用 **PP-DocLayoutV4**（`--layout-model` / `DTOCR_LAYOUT_MODEL`，默认 `assets/layout`）实时检测版面；`--layout-device` 默认 `auto`，安装 `paddlepaddle-gpu` 后自动走 GPU（1,651 页约 2 分钟，峰值显存约 2.8 GB），否则自动回退 CPU 8 进程检测。
2. 参考[部署说明](../../docs/deployment.md)安装依赖、下载权重并准备 vLLM 识别服务。解码参数见[配置文件](../../config/generation.json)。
3. 评分机需要安装 Docker，设置 `GT` 指向 `OmniDocBench.json`，并按 [OmniDocBench 官方文档](https://github.com/opendatalab/OmniDocBench/blob/main/README.md)拉取官方评测 Docker 镜像（`ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204`）。`EVALUATION_IMAGE` 默认使用该镜像，仅在改用自定义镜像名或内网镜像时需手动指定。

### 运行推理（支持单卡与多卡）

使用 `scripts/start.sh` 启动单卡或多卡 vLLM 识别服务（默认使用 `--gpu-memory-utilization 0.85`、`--max-num-seqs 2048`、`VLLM_BATCH_INVARIANT=0`；如需强制 batch 不变性，可显式设置 `VLLM_BATCH_INVARIANT=1`，启动脚本会自动附带 `--attention-backend FLASH_ATTN`）：

~~~bash
# 单卡启动（单张 80 GB A800 即可复现 97.83）
bash scripts/start.sh --model /path/to/weights --gpus 0 --port 8000

# 多卡启动（例如 8 卡，start.sh 会输出逗号分隔的 DTOCR_VLLM_URL）
# bash scripts/start.sh --model /path/to/weights --gpus 0,1,2,3,4,5,6,7 --port 8000
~~~

在另一个终端导出 `scripts/start.sh` 输出的 `DTOCR_VLLM_URL`，并运行 `benchmarks/omnidocbench/predict.py`：

~~~bash
export DTOCR_VLLM_URL=http://127.0.0.1:8000/v1
export DTOCR_LAYOUT_MODEL="$PWD/assets/layout"
python benchmarks/omnidocbench/predict.py --images "$IMAGES" --output runs/example --concurrency 128
~~~

`--concurrency` 控制每个 VLM 端点的并发请求数（默认 `128`，范围 `1–2048`），`--layout-device` 可选 `auto`（推荐，优先 GPU）、`gpu:0` 或 `cpu`。按上述默认配置在单张 80 GB A800 上即可复现综合分 **97.83**（Text Edit 0.0249、Formula CDM 98.87、Table TEDS 97.11、Table TEDS-S 98.74）。当 `DTOCR_VLLM_URL` 传入多个逗号分隔的端点地址时，`predict.py` 会自动跨多卡并发分发请求。运行目录下的 `checkpoint.json` 记录推理配置，`concurrency.json` 记录实际并发峰值。

### 官方评分

评测采用 [OmniDocBench 官方文档](https://github.com/opendatalab/OmniDocBench/blob/main/README.md)推荐的预构建 Docker 镜像（`ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204`，内置 Python 3.10、TeX Live 2025、ImageMagick 7.1.1-47 和 Ghostscript 9.55.0）。

先在评分机拉取（并可选校验）镜像：

~~~bash
docker pull ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204

# 可选：校验镜像内的评测运行环境
docker run --rm --entrypoint bash \
  ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204 \
  -lc 'bash script/verify_repro_runtime.sh'
~~~

对包含 `predictions/` 的运行目录执行封装脚本（默认挂载 [config/evaluation.yaml](../../config/evaluation.yaml)，匹配、CDM、TEDS 各使用 16 个工作进程，两项匹配超时均为 2,520 秒）：

~~~bash
./benchmarks/omnidocbench/evaluate.sh runs/example --check-only
./benchmarks/omnidocbench/evaluate.sh runs/example
python3 scripts/score.py runs/example/result
~~~

也可以参照 OmniDocBench 官方方式直接运行 Docker 容器进行评测：

~~~bash
docker run --rm \
  --entrypoint bash \
  -v "$GT":/workspace/gt/your_gt.json:ro \
  -v "$PWD/runs/example/predictions":/workspace/data_md/predictions:ro \
  -v "$PWD/runs/example/result":/workspace/result \
  -v "$PWD/config/evaluation.yaml":/workspace/configs/custom.yaml:ro \
  ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204 \
  -c 'python pdf_validation.py --config configs/custom.yaml'
~~~

封装脚本按 `OmniDocBench.json` 核对预测覆盖情况，空白页原样计分，并从逐页数据独立核算结果、检查匹配回退和异常计数。输出位置为 `runs/example/score.json`，其中 `text_edit` 是原始文本编辑距离，`TEDS_S` 是百分制表格结构分。
