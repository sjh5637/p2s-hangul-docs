"""Check a PDF exported by Hangul: page fill, short wrapped lines, colored text, leftover words,
and (with --src) words split in the middle at a line end.

usage: python check_pdf.py <result.pdf> [--words 작년학교명,확인 필요] [--from-page 2] [--src result.hwpx] [-v]
- short: a wrapped line of 6 characters or less (1~2 letters left on a line look bad)
- colors: text colors other than black/white (blue left in a final version)
- words: words that must not remain (last year's school, [확인 필요], ...)
- src: the .hwpx the PDF came from. A line end is a "word split" when the source has no
  space there (e.g. '맞|춘'). Hangul wraps by character unless the paragraph uses 어절 wrapping.
  Splits in short paragraphs (bullet items, table cells) are counted as problems. Splits in long
  paragraphs (more than LONG letters) are only summed up: long body text in a form that wraps by
  character has them everywhere. -v lists them too.
-v prints every line with its position.
"""
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

import pymupdf

pdf = sys.argv[1]
words = sys.argv[sys.argv.index("--words") + 1].split(",") if "--words" in sys.argv else []
first = int(sys.argv[sys.argv.index("--from-page") + 1]) if "--from-page" in sys.argv else 2
src_path = sys.argv[sys.argv.index("--src") + 1] if "--src" in sys.argv else None
verbose = "-v" in sys.argv


def hwpx_chars(path):
    """source text without whitespace + flag 'whitespace before this char' (line breaks count)"""
    hp = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
    z = zipfile.ZipFile(path)
    out = []
    for name in sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n)):
        for p in ET.fromstring(z.read(name)).iter(hp + "p"):
            for run in p.findall(hp + "run"):
                for t in run.findall(hp + "t"):
                    out.append(t.text or "")
                    for c in t:
                        out.append("\n" if c.tag.endswith("lineBreak") else " ")
                        out.append(c.tail or "")
            out.append("\x00")  # paragraph end
    chars, space_before, para_of, sizes, gap = [], [], [], [0], True
    for ch in "".join(out):
        if ch == "\x00":
            gap = True
            sizes.append(0)
        elif ch.isspace():
            gap = True
        else:
            chars.append(ch)
            space_before.append(gap)
            para_of.append(len(sizes) - 1)
            sizes[-1] += 1
            gap = False
    return "".join(chars), space_before, [sizes[p] for p in para_of]


def joinable(ch):
    return ("가" <= ch <= "힣") or ch.isalnum()


SRC = hwpx_chars(src_path) if src_path else None
LONG = 60  # letters (no spaces) in a paragraph; above this a split is "long paragraph" info only


def word_split(l1, l2):
    """Letter count of the source paragraph when the source runs l1's end straight into l2's start
    without a space, else 0.
    Lines of 4 letters or less are skipped: narrow title cells of forms stack 1~4 letters per line on purpose.
    If the same letters also appear with a space or line break at that point, it is not counted."""
    if len(l1.replace(" ", "")) < 5:
        return 0
    a, b = l1.replace(" ", "")[-4:], l2.replace(" ", "")[:4]
    if not b or not (joinable(a[-1]) and joinable(b[0])):
        return 0
    if not ("가" <= a[-1] <= "힣" or "가" <= b[0] <= "힣"):
        return 0
    text, space_before, para_size = SRC
    hits = [m.start() for m in re.finditer(re.escape(a + b), text)]
    if hits and all(not space_before[h + len(a)] for h in hits):
        return para_size[hits[0] + len(a)]
    return 0
SKIP = set("주요활동∧∨세부내용약") | {"○ 본문", "○ 표지"}
MARKS = ("-", "·", "○", "□", "❶", "❷", "❸", "❹", "❺", "❻", "❼", "❽", "❾", "①", "②", "③", "④", "⑤", "⑥")

doc = pymupdf.open(pdf)
all_text, colors, problems, long_splits = "", {}, 0, []
for pno, page in enumerate(doc, 1):
    rows = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            t = "".join(s["text"] for s in l["spans"]).strip()
            for s in l["spans"]:
                if s["text"].strip() and s["color"] not in (0, 0xFFFFFF):
                    colors.setdefault(hex(s["color"]), []).append((pno, s["text"].strip()[:30]))
            if t:
                rows.append((round(l["bbox"][1], 1), round(l["bbox"][0]), t, l["bbox"]))
    rows.sort(key=lambda r: r[:3])
    if SRC:
        # Hangul PDFs often put each wrapped line in its own block, so pair lines by position:
        # the next line starts just below and at about the same left edge (hanging indent allowed)
        for y, x, t, bb in rows:
            h = bb[3] - bb[1]
            for y2, x2, t2, bb2 in rows:
                if 0 < bb2[1] - bb[1] <= 2.2 * h and bb[0] - 40 <= bb2[0] <= bb[0] + 60:
                    size = word_split(t, t2)
                    if not size:
                        continue
                    where = "p%d y=%5.1f ...%s|%s..." % (pno, y, t[-8:], t2[:8])
                    if size <= LONG:
                        problems += 1
                        print("   %s   <-- word split (낱말 중간 줄바꿈, 짧은 항목)" % where)
                    else:
                        long_splits.append(where)
                        if verbose:
                            print("   %s   (word split in long paragraph)" % where)
                    break
    all_text += page.get_text()
    last = max((r[0] for r in rows), default=0) / page.rect.height
    print("page %d: %d lines, last text at %.1f%% of page" % (pno, len(rows), last * 100))
    for y, x, t, _ in rows:
        short = pno >= first and len(t) <= 6 and t not in SKIP and not t.startswith(MARKS) and not t[:1].isdigit()
        problems += short
        if short or verbose:
            print("   y=%5.1f x=%3d %s%s" % (y, x, t, "   <-- short line" if short else ""))
print("pages:", len(doc))
if long_splits:
    print("word split in long paragraphs (not counted; usual when body text wraps by character): %d, e.g. %s"
          % (len(long_splits), long_splits[:2]))
for c, spans in colors.items():
    problems += 1
    print("color %s: %d spans, e.g. %s" % (c, len(spans), spans[:3]))
for w in words:
    n = all_text.count(w)
    if n:
        problems += 1
        print("word left: %r x%d" % (w, n))
print("OK" if not problems else "CHECK %d item(s)" % problems)
