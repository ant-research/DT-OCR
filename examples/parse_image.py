"""Parse a document image and inspect every detected block."""

import sys
from pathlib import Path

from dtocr import DTOCR

if len(sys.argv) < 2:
    raise SystemExit(f"Usage: python {Path(__file__).name} <path/to/image.png>")

image = Path(sys.argv[1])
with DTOCR() as client:
    doc = client.parse(image, visualize=True)
    for block in doc.pages[0].blocks:
        print(block.id, block.label, block.bbox, block.content[:48])
    print(doc.save("output/image-example"))
