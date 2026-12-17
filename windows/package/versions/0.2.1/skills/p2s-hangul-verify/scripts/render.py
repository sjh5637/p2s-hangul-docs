"""Render PDF pages to PNG and report the lowest non-white row per page."""
import sys
from pathlib import Path

import pymupdf

pdf, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
zoom = float(sys.argv[3]) if len(sys.argv) > 3 else 1.3
out_dir.mkdir(parents=True, exist_ok=True)
doc = pymupdf.open(pdf)
for i, page in enumerate(doc):
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    path = out_dir / f"p{i + 1}.png"
    pix.save(path)
    gray = page.get_pixmap(matrix=pymupdf.Matrix(0.5, 0.5), colorspace=pymupdf.csGRAY)
    w, h, s = gray.width, gray.height, gray.samples
    last = 0
    for y in range(h):
        row = s[y * w:(y + 1) * w]
        if min(row) < 200:
            last = y
    print(f"page {i + 1}: content ends at {last / h:.1%} of page height -> {path}")
