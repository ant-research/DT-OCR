# DT-OCR-1.0 · Model card

[中文首页](README_zh-CN.md) · [English](README.md) · [部署](docs/deployment.md) · [OmniDocBench](benchmarks/omnidocbench/README_zh-CN.md)

DT-OCR-1.0 parses documents into Markdown and structured JSON. It detects page regions, recognizes their contents and assembles them in reading order. You can also send individual text, table and formula crops directly to the recognizer.

## 模型规格

| 项目 | 说明 |
|---|---|
| 模型名称 | DT-OCR-1.0 |
| 推理服务 ID | `dtocr-1.0` |
| 识别模型 | 视觉语言模型，语言部分 24 层，视觉部分 12 层 |
| 参数规模 | 约 0.853B，BF16 |
| 输入 | PDF、PNG、JPEG、WebP、BMP、TIFF |
| 输出 | Markdown、HTML 表格、LaTeX 公式、带像素坐标和阅读顺序的 JSON |
| 推理方式 | PP-DocLayoutV4 版面分析（推荐 GPU，兼容 CPU），vLLM 提供区域识别，可部署一个或多个副本 |

识别模型含 852,985,920 个权重元素，语言部分 752,393,024 个，视觉部分 100,592,896 个。共享嵌入权重只计一次。版面检测模型单独加载，未计入上述参数规模。

## 性能与适用范围

在 [OmniDocBench v1.6 模型对比图](docs/assets/omnidocbench-v1.6-comparison.png)中，DT-OCR 的综合分为 **97.83**。[评测文档](benchmarks/omnidocbench/README_zh-CN.md)提供分项成绩。

适用于文档数字化、检索入库、表格整理和公式转写。多页文件按页处理。跨页表格拼接与图表语义问答未纳入本次评测。识别可能出现漏字、数字拆分、公式错误或阅读顺序偏差。请对照原件复核关键数据。

## 模型获取与使用

模型权重托管于 [Hugging Face (`inclusionAI/DT-OCR-1.0`)](https://huggingface.co/inclusionAI/DT-OCR-1.0)，请按[模型下载](docs/download.md)与[部署指南](docs/deployment.md)下载并配置模型目录。处理敏感文档前，请确认上游服务有权接收文档图像，并限制日志和结果文件的访问范围。

本项目采用 [Apache License 2.0](LICENSE) 开源许可，第三方组件与依赖遵循各自授权协议。另见[法律说明](LEGAL.md)。

## Third-party materials

- The inference libraries, layout model and other dependencies remain subject to their respective terms.
