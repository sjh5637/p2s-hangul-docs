"""Replace text inside HWPX runs and color the new parts (default blue) for review.

usage: python mark_edits.py <in.hwpx> <edits.json> <out.hwpx>

edits.json:
{
  "color": "#0000FF",
  "edits": [
    {"old": "(2025.3.1.~2026.2.28.)", "new": [["(", false], ["2026.3.1.~2027.2.28.", true], [")", false]], "count": 2},
    {"old": "가나초등학교", "new": [["다라초등학교", true]]},
    {"old": "6학년", "new": [["3학년", true]], "count": 3}
  ]
}
- "old" is matched inside one plain text run (a run that holds only <hp:t>). Text split across
  runs is not found: look at the runs with outline.py and use the exact run text.
- "new" is a list of [text, colored]; text before/after "old" in the run keeps its original shape.
- "count" (default 1) is how many runs must contain "old"; a different number stops the script.
- For each character shape used by a colored part, one colored copy is added to header.xml.
- Edited paragraphs lose their linesegarray so Hangul lays them out again.
Works in memory with zipfile (no unzip to TEMP).
"""
import copy
import json
import re
import sys
import zipfile

from lxml import etree

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
src, spec_path, dst = sys.argv[1:4]
spec = json.load(open(spec_path, encoding="utf-8"))
color = spec.get("color", "#0000FF")

zin = zipfile.ZipFile(src)
header = zin.read("Contents/header.xml").decode("utf-8")
sections = sorted(n for n in zin.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n))
roots = {n: etree.fromstring(zin.read(n)) for n in sections}
colored = {}  # original charPr id -> colored copy id


def colored_id(cp):
    global header
    if cp in colored:
        return colored[cp]
    m = re.search(r'<hh:charProperties itemCnt="(\d+)">', header)
    new_id = int(m.group(1))
    body = re.search(r'<hh:charPr id="%s" .*?</hh:charPr>' % cp, header, re.S).group(0)
    body = body.replace('<hh:charPr id="%s" ' % cp, '<hh:charPr id="%d" ' % new_id, 1)
    body, n = re.subn(r'textColor="#[0-9A-Fa-f]{6}"', 'textColor="%s"' % color, body, count=1)
    assert n == 1, cp
    header = header.replace("</hh:charProperties>", body + "</hh:charProperties>", 1)
    header = header.replace(m.group(0), '<hh:charProperties itemCnt="%d">' % (new_id + 1), 1)
    colored[cp] = str(new_id)
    return colored[cp]


def run_text(r):
    return "".join("".join(t.itertext()) for t in r.findall(HP + "t"))


def plain(r):
    return len(r) > 0 and all(etree.QName(c).localname == "t" for c in r)


for e in spec["edits"]:
    old, want = e["old"], e.get("count", 1)
    hits = [r for root in roots.values() for r in root.iter(HP + "run") if plain(r) and old in run_text(r)]
    if len(hits) != want:
        sys.exit("STOP: %r found in %d runs, expected %d" % (old, len(hits), want))
    for r in hits:
        full, cp = run_text(r), r.get("charPrIDRef")
        before, after = full.split(old, 1)
        parts = ([(before, False)] if before else []) + [tuple(x) for x in e["new"]] + ([(after, False)] if after else [])
        parent = r.getparent()
        pos = parent.index(r)
        parent.remove(r)
        for k, (text, is_colored) in enumerate(parts):
            nr = etree.Element(HP + "run", charPrIDRef=colored_id(cp) if is_colored else cp)
            etree.SubElement(nr, HP + "t").text = text
            parent.insert(pos + k, nr)
        for lsa in parent.findall(HP + "linesegarray"):
            parent.remove(lsa)
    print("ok %d x %r" % (len(hits), old))

new = {n: etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True) for n, root in roots.items()}
new["Contents/header.xml"] = header.encode("utf-8")
with zipfile.ZipFile(dst, "w") as zout:
    for info in zin.infolist():
        zout.writestr(copy.copy(info), new.get(info.filename, zin.read(info.filename)), compress_type=info.compress_type)
print("written", dst, "| colored copies", colored)
