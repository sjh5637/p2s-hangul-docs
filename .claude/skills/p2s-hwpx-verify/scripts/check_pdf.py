"""Check a PDF exported by Hangul: page fill, short wrapped lines, colored text, leftover words.

usage: python check_pdf.py <result.pdf> [--words 작년학교명,확인 필요] [--from-page 2] [-v]
- short: a wrapped line of 6 characters or less (1~2 letters left on a line look bad)
- colors: text colors other than black/white (blue left in a final version)
- words: words that must not remain (last year's school, [확인 필요], ...)
-v prints every line with its position.
"""
import sys

import pymupdf

pdf = sys.argv[1]
words = sys.argv[sys.argv.index("--words") + 1].split(",") if "--words" in sys.argv else []
first = int(sys.argv[sys.argv.index("--from-page") + 1]) if "--from-page" in sys.argv else 2
verbose = "-v" in sys.argv
SKIP = set("주요활동∧∨세부내용약") | {"○ 본문", "○ 표지"}
MARKS = ("-", "·", "○", "□", "❶", "❷", "❸", "❹", "❺", "❻", "❼", "❽", "❾", "①", "②", "③", "④", "⑤", "⑥")

doc = pymupdf.open(pdf)
all_text, colors, problems = "", {}, 0
for pno, page in enumerate(doc, 1):
    rows = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            t = "".join(s["text"] for s in l["spans"]).strip()
            for s in l["spans"]:
                if s["text"].strip() and s["color"] not in (0, 0xFFFFFF):
                    colors.setdefault(hex(s["color"]), []).append((pno, s["text"].strip()[:30]))
            if t:
                rows.append((round(l["bbox"][1], 1), round(l["bbox"][0]), t))
    rows.sort()
    all_text += page.get_text()
    last = max((r[0] for r in rows), default=0) / page.rect.height
    print("page %d: %d lines, last text at %.1f%% of page" % (pno, len(rows), last * 100))
    for y, x, t in rows:
        short = pno >= first and len(t) <= 6 and t not in SKIP and not t.startswith(MARKS) and not t[:1].isdigit()
        problems += short
        if short or verbose:
            print("   y=%5.1f x=%3d %s%s" % (y, x, t, "   <-- short line" if short else ""))
print("pages:", len(doc))
for c, spans in colors.items():
    problems += 1
    print("color %s: %d spans, e.g. %s" % (c, len(spans), spans[:3]))
for w in words:
    n = all_text.count(w)
    if n:
        problems += 1
        print("word left: %r x%d" % (w, n))
print("OK" if not problems else "CHECK %d item(s)" % problems)
