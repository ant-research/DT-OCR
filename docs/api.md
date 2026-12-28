# HTTP API

[部署指南](deployment.md) · [Python 客户端](usage.md) · [请求示例](../examples/http_client.py)

Start the service with `dtocr serve`. The default base URL is `http://127.0.0.1:8080`. The interactive schema is available at `/docs`. Send binary files with `multipart/form-data`. Both conversion endpoints return the same JSON representation as `Document.to_dict()`.

| Method | Path | 用途 |
|---|---|---|
| GET | `/health` | 进程存活，返回 `{"status":"ok"}` |
| GET | `/ready` | 检查各 vLLM 模型名，加载已配置的版面检测器。返回 `status` 与 `document` |
| GET | `/model/info` | 返回服务版本、模型名、副本数、并发、版面、页数和上传限制 |
| POST | `/parse` | 必填 `file`，解析图片或 PDF 的整页版面 |
| POST | `/recognize` | 必填 `file` 和 `task`，任务为 `text`、`table`、`formula` 之一 |

~~~bash
curl -fsS http://127.0.0.1:8080/model/info
curl -fsS http://127.0.0.1:8080/parse -F file=@document.pdf
curl -fsS http://127.0.0.1:8080/recognize -F file=@table.png -F task=table
~~~

示例返回值节选，完整字段见[输出约定](usage.md)。

~~~json
{
  "model": "dtocr-1.0",
  "source": "document.pdf",
  "page_count": 1,
  "pages": [
    {
      "page_id": 1,
      "width": 1400,
      "height": 1767,
      "blocks": [
        {"id": 0, "type": "text", "label": "header", "bbox": [82, 72, 490, 105], "content": "NORTH PIER / RESEARCH"}
      ]
    }
  ]
}
~~~

### 限制与错误处理

默认 `--max-upload-mb 32`，`--max-pages 100`，`--max-pixels 40000000`。声明过大的请求会在解析 multipart 前拒绝，读取文件时再按实际字节数校验。客户端不能传入服务器文件路径、权重路径、后端地址或命令。每次转换使用独立的临时目录，请求完成后清理。响应仅含 JSON。若需要标注图片，使用 CLI 或 SDK。

| 状态码 | 处理建议 |
|---|---|
| 400 / 413 | 检查空文件、上传大小及表单开销 |
| 415 / 422 | 检查扩展名、文件内容、任务名称、PDF 加密状态和页数限制 |
| 502 | 检查服务端转换环境、推理服务和客户端超时 |
| 503 | 检查版面模型配置或后端就绪情况 |

内置服务适合受信任的网络。对外部署时，在网关设置身份验证、TLS、上传和排队限制、请求超时。`DTOCR_API_KEY` 仅供服务访问上游 vLLM。对接浏览器时，显示 OCR 返回的 HTML 前要做安全过滤。每个进程共享一个版面检测器，按文档排队，文档内部按区域并发。多进程部署要为每个进程分别预留内存和上游并发。
