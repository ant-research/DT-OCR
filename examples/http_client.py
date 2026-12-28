"""Send a document (and optional cropped table image) to a running dtocr serve process."""

import os
import sys
from pathlib import Path

import httpx

if len(sys.argv) < 2:
    raise SystemExit(f"Usage: python {Path(__file__).name} <document> [table_crop.png]")

doc_path = Path(sys.argv[1])
requests = [("/parse", doc_path, {})]
if len(sys.argv) >= 3:
    requests.append(("/recognize", Path(sys.argv[2]), {"task": "table"}))

url = os.getenv("DTOCR_API_URL", "http://127.0.0.1:8080")
with httpx.Client(base_url=url, timeout=600, trust_env=False) as client:
    print(client.get("/ready").raise_for_status().json())
    for endpoint, path, form in requests:
        with path.open("rb") as stream:
            response = client.post(endpoint, files={"file": (path.name, stream)}, data=form)
        print(response.raise_for_status().json()["markdown"])
