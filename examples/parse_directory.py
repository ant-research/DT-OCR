"""Process an input directory recursively, verifying any previous outputs."""

import sys
from pathlib import Path

from dtocr.cli import main

if len(sys.argv) < 2:
    raise SystemExit(f"Usage: python {Path(__file__).name} <path/to/input_dir>")

source = sys.argv[1]
raise SystemExit(main(["parse", source, "-o", "output/batch-example", "--skip-existing"]))
