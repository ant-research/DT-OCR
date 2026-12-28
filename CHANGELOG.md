# 更新记录 · Changelog

## 未发布

- SDK、命令行和 HTTP 服务默认每个 VLM 端点最多并发 64 个请求，最高支持 2048 并发。
- 默认启用[页面级 Markdown 修正](docs/usage.md)，按上下文处理公式、表格与标题；SDK 与命令行均可关闭该步骤。
- 精简仓库结构：合并配置至 `config/`，切换至 OmniDocBench 官方 Docker 评测镜像，并统一通过 `benchmarks/omnidocbench/predict.py` 支持单卡与多卡复现。

## 1.0.0 · 2026-12-21

- 提供 [Python SDK、命令行](docs/usage.md)、[HTTP 服务](docs/api.md)和 [Docker 部署](docs/deployment.md)。
- 支持图片、多页 PDF、目录批处理和文本、表格、公式裁图识别。
- 导出完整 Markdown、分页面文本、结构化 JSON、版面标注图和文件校验清单。
- 发布[四页效果示例](docs/gallery.md)与 [OmniDocBench v1.6 评测结果和复现步骤](benchmarks/omnidocbench/README_zh-CN.md)。
