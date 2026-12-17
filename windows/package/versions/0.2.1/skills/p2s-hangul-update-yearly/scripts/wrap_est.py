"""Estimate how Hangul wraps each line of text, before building, to avoid 1~2 letter leftovers.

usage: python wrap_est.py <lines.txt> [--cap1 33.0] [--cap2 31.3] [--prefix " - "] [-a]
One bullet per line in lines.txt (UTF-8). Prints flagged lines only unless -a.
Width units: Hangul/full-width = 1.0, space = 0.5, , . ( ) = 0.35, other ASCII = 0.55.
Default caps were measured on 휴먼명조 13pt, letter spacing -4%, cell width 41702 with
hanging indent 1935 (cap1 = first line incl. prefix, cap2 = following lines).
Measure again for other fonts/widths: compare with check_pdf.py -v and adjust caps.
Also prints the row height estimate: lines*1300 + (lines-1)*780 + 282 (13pt, 160%).
"""
import sys


def cw(ch):
    if ch == " ":
        return 0.5
    if ch in ",.()":
        return 0.35
    return 0.55 if ord(ch) < 128 else 1.0


def wrap(text, cap1, cap2):
    lines, cur, w, cap = [], "", 0.0, cap1
    for ch in text:
        if w + cw(ch) > cap and cur:
            lines.append((cur, w))
            cur, w, cap = "", 0.0, cap2
            if ch == " ":
                continue
        cur += ch
        w += cw(ch)
    lines.append((cur, w))
    return lines


def opt(name, default):
    return type(default)(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


cap1, cap2, prefix = opt("--cap1", 33.0), opt("--cap2", 31.3), opt("--prefix", " - ")
total = 0
for raw in open(sys.argv[1], encoding="utf-8"):
    text = raw.rstrip("\n")
    if not text.strip():
        continue
    lines = wrap(prefix + text, cap1, cap2)
    total += len(lines)
    last = lines[-1][1]
    flags = []
    if len(lines) > 1 and last < 6:
        flags.append("ORPHAN")
    if (len(lines) == 1 and cap1 - last < 0.8) or (len(lines) > 1 and last < 1.5):
        flags.append("EDGE")
    if flags or "-a" in sys.argv:
        print("%d %-12s %s" % (len(lines), " ".join(flags), " / ".join("%s[%.1f]" % l for l in lines)))
print("total lines %d, height if one row per line: %d" % (total, total * 1300 + max(total - 1, 0) * 780 + 282))
