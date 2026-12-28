# CLI 与 Python SDK

[快速上手](../README_zh-CN.md) · [部署](deployment.md) · [HTTP](api.md) · [示例](gallery.md)

### CLI

~~~bash
dtocr --help
dtocr doctor
dtocr parse document.pdf -o output --visualize
dtocr parse documents/ -o output/tree --skip-existing
dtocr parse table.png --task table -o output/table
~~~

| 参数 | 默认值 | 含义 |
|---|---|---|
| `--task` | `document` | 整页检测及识别。`text`、`table`、`formula` 将每页作为一个裁剪区域 |
| `--layout-model` | `DTOCR_LAYOUT_MODEL` | 本机的版面模型目录 |
| `--layout-device` | `DTOCR_LAYOUT_DEVICE` 或 `auto` | 版面检测设备：`auto`（有 GPU 时自动用 `gpu:0`，否则 `cpu`）、`gpu:0`/`cuda:0` 或 `cpu` |
| `--vllm-url` | `DTOCR_VLLM_URL` 或 `http://127.0.0.1:8000/v1` | 逗号分隔的副本地址 |
| `--model` | `DTOCR_MODEL` 或 `dtocr-1.0` | 后端声明的模型 ID |
| `--concurrency` | 64 | 每个 VLM 端点的最大并发请求数，范围 1–2048 |
| `--dpi` | 200 | PDF 渲染分辨率，范围 36–600 |
| `--max-tokens` / `--timeout` | 16384 / 600 | 每个区域的生成上限与单次请求超时秒数 |
| `--max-pages` / `--max-pixels` | 1000 / 40000000 | 单文件页数与单页像素数上限 |
| `-o` / `--output` | `output` | 结果根目录 |
| `--visualize` | 关闭 | 输出带区域编号和类别的标注图 |
| `--no-page-rules` | 不传，默认启用页面规则 | 在 `parse` 或 `serve` 中关闭最后一步页面级 Markdown 修正 |
| `--skip-existing` | 关闭 | 校验现有输出，复用完整且一致的结果 |

输入支持 PDF、PNG、JPG/JPEG、BMP、WebP、TIF/TIFF。文件按页渲染到临时目录。文档模式复用一个版面模型，默认 `auto`（装有 `paddlepaddle-gpu` 时自动在 GPU 上以批大小 16 推理，否则在 CPU 上以 2 线程推理），每外层批次最多处理 64 页。裁图模式每批最多处理 4 页。图片会按 EXIF 方向转正并处理透明背景。建议为中文 PDF 准备嵌入字体或安装 CJK 字体。裁图模式用于单个区域，长边超过 2,048 像素时等比缩小。

单文件输出位于 `<output>/<文件名主干>/`。批处理递归读取子目录，忽略软链接文件和位于输入目录内的输出目录。批处理的结果目录保留相对路径和原始扩展名，例如 `output/tree/sub/report.pdf/report.md`。有文件失败时继续处理其他文件，最终退出码为 1。

~~~text
output/report/
├── report.md
├── report.json
├── pages/page_0001.md
├── visualization/page_0001.jpg
└── manifest.json
~~~

每个文档先在临时目录中写完再发布。默认拒绝覆盖已有目录。恢复时核对输入、模型服务配置、版面文件、解码参数和输出文件是否齐全。`manifest` 同名文档的正文文件会增加 `.output`。如果同一地址和模型名背后的权重有变动，请使用新的输出目录。

### Python

~~~python
from dtocr import DTOCR, DTOCRConfig

cfg = DTOCRConfig(concurrency=64, dpi=200)
with DTOCR(cfg) as ocr:
    ocr.check_ready()
    report = ocr.parse("document.pdf", visualize=True)
    print(report.page_count, report.metadata["blank_pages"])
    print(report.pages[0].markdown)
    for page in report.pages:
        for block in page.blocks:
            if block.type == "table":
                print(page.page_id, block.bbox, block.content)
    print(ocr.parse("table.png", task="table").markdown)
    data = report.to_dict()
    report.save("output/sdk-example")
~~~

使用 `with` 可跨文档复用连接池和版面模型。单独调用 `DTOCR().parse(...)` 会自动打开和释放连接池。裁图模式可调用 `ocr.check_ready(layout=False)`。

### 页面级 Markdown 修正

默认在每页区域合并后，根据版面和上下文修正公式、表格、标题及上下标。整页和裁图任务都会执行这一步，不增加识别请求，`Block.content` 保留区域结果。部分纯数学表格会转成 LaTeX 数组，缩写标题和代码中的公式也可能被改写。

需要保留原有合并格式时，Python 使用 `DTOCRConfig(page_rules=False)`，命令行使用 `--no-page-rules`。输出的 `metadata.page_rules` 记录开关状态。`--skip-existing` 会校验该设置，切换设置或处理升级前的结果时请选用新的输出目录。

### 输出约定

| 对象 | 字段及约定 |
|---|---|
| `Document` | `source` 仅含文件名。`markdown` 按原页序以两个换行符连接，`pages` 保留空白页 |
| `Page` | `page_id` 从 1 开始。`width`、`height` 对应转正或渲染后的像素尺寸 |
| `Block` | `id` 是页面内的区域索引。`reading_order` 表示阅读顺序，未分配时为 `null`。`label` 是检测类别，`type` 是识别任务或 `skip` |
| `bbox` / `polygon_px` | 左上角为原点，x 向右，y 向下。边框为 `[left, top, right, bottom]`，多边形为像素点列表。边框描述检测区域，裁剪表格时可向右、向下扩展 |
| `content` | 区域内容，表格由 OTSL 转成 HTML。最终页级输出会处理标题、页眉、单格表格与公式编号 |
| `layout_score` / `retries` | 检测置信度及触发过的纠错类型。检测置信度不表示文字准确率 |
| `metadata` | 模型、配置、哈希、`blank_pages` 和 `empty_regions`。不保存 API 密钥 |

识别服务请求异常会使本次文档转换失败。空内容则保留，并在元数据中计数。预测结果用于生成可编辑初稿，金额、公式、扫描件的阅读顺序等关键内容需要对照原件。
