# 开发与验证 · Development

[首页](../README_zh-CN.md) · [版本记录](../CHANGELOG.md) · [OmniDocBench](../benchmarks/omnidocbench/README_zh-CN.md)

## 代码结构

| 路径 | 职责 |
|---|---|
| `src/dtocr/client.py`、`config.py`、`schema.py` | SDK 生命周期、配置、结果对象和原子写入 |
| `src/dtocr/io/` | EXIF、PDF 分页渲染、标注图 |
| `src/dtocr/layout/` | 页面布局检测、版面序列化 |
| `src/dtocr/recognition/` | 表格裁剪、提示词、识别及纠错 |
| `src/dtocr/backend/` | 按端点限制并发、独立 vLLM 进程管理 |
| `src/dtocr/postprocess/` | OTSL 转 HTML、公式和段落合并 |
| `src/dtocr/cli.py`、`api/` | CLI、FastAPI 服务 |
| `benchmarks/omnidocbench/` | OmniDocBench 评测入口与复现文档 |
| `scripts/` | 安装、模型下载、vLLM 启动与评分校验脚本 |

## 本地检查

Python 3.10 以上。从仓库根目录执行：

~~~bash
python -m pip install -e '.[dev]'
ruff check src examples benchmarks
~~~

## 构建与验收

~~~bash
python -m pip wheel --no-deps --wheel-dir dist .
docker build -t dtocr:1.0.0-sdk .
~~~

在新的虚拟环境中安装 wheel。按[部署说明](deployment.md)配置真实后端与版面目录，先执行 `dtocr doctor`，再运行四个[示例](../examples/)。核对同一 PDF 的 `page_count`、块数和 Markdown，检查裁图产生表格。相同参数重复运行 `--skip-existing` 时应复用完整文件。

更新影响识别、裁剪或合并行为时，使用[标准集复现](../benchmarks/omnidocbench/README_zh-CN.md)另起运行名。记录实际模型、版本、空白页、传输失败、逐项分母和当次评分。新增结果单独记录，便于复查。
