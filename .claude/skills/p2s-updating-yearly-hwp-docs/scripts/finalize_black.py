"""Turn review-colored text black for the final version (character shapes in header.xml).

usage: python finalize_black.py <in.hwpx> <out.hwpx> [--color #0000FF]
Every charPr whose textColor equals --color (default blue) becomes #000000.
Prints the changed charPr ids; check the rendered PDF with check_pdf.py afterwards.
"""
import copy
import re
import sys
import zipfile

args = [a for a in sys.argv[1:] if not a.startswith("--")]
color = sys.argv[sys.argv.index("--color") + 1] if "--color" in sys.argv else "#0000FF"
if "--color" in sys.argv:
    args.remove(color)
src, dst = args
zin = zipfile.ZipFile(src)
header = zin.read("Contents/header.xml").decode("utf-8")
ids = re.findall(r'<hh:charPr id="(\d+)" [^>]*textColor="%s"' % re.escape(color), header, re.I)
header = re.sub(r'textColor="%s"' % re.escape(color), 'textColor="#000000"', header, flags=re.I)
with zipfile.ZipFile(dst, "w") as zout:
    for info in zin.infolist():
        data = header.encode("utf-8") if info.filename == "Contents/header.xml" else zin.read(info.filename)
        zout.writestr(copy.copy(info), data, compress_type=info.compress_type)
print("black now:", ids or "none")
