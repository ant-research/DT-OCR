"""Render a PDF at 200 DPI and write per-page files."""

import sys
from pathlib import Path

from dtocr import DTOCR, DTOCRConfig

if len(sys.argv) < 2:
    raise SystemExit(f"Usage: python {Path(__file__).name} <path/to/document.pdf>")

pdf = Path(sys.argv[1])
with DTOCR(DTOCRConfig(dpi=200)) as client:
    doc = client.parse(pdf, visualize=True)
    print(doc.page_count, "pages")
    print(doc.markdown)
    print(doc.save("output/pdf-example"))
