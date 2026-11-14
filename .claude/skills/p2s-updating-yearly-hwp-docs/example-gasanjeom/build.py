"""Example (2026 학교폭력 예방 기여 교원 가산점 신청서): rebuild the detail pages at a chosen length.

Run from this folder so `import content` finds content.py:
usage: python build.py <base.hwpx> <A|B|C> <out.hwpx>
  A = everything (cover + 3 detail pages), B = detail in 2 pages, C = whole document in 2 pages.
Form assumptions (check with outline.py before reuse): top-level paragraph 3 = cover table,
paragraph 5 = first detail page (1x2 frame table: left label cell, right cell holding a section
title paragraph and an inner 1-column table of gray header rows + content rows).
Text lives in content.py; LAYOUT below decides which items go on which page.
The cover is kept (text fixes only, all text black). The detail section is rebuilt
page by page: one outer frame table per page, inner tables per section.
"""
import copy
import re
import sys
import zipfile

from lxml import etree

import content as T

BASE, VARIANT, DST = sys.argv[1], sys.argv[2], sys.argv[3]
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
NUM = [chr(0x2776 + i) for i in range(8)]  # ❶..❽

# page layout per variant: list of pages, each a list of (section, item) in order
ALL = [(s, i) for s in range(3) for i in range(len(T.NAMES[s]))]


def items(spec):
    out = []
    for s, a, b in spec:
        out += [(s, i) for i in range(a, b)]
    return out


LAYOUT = {
    "A": [items([(0, 0, 6)]), items([(0, 6, 8), (1, 0, 6)]), items([(2, 0, 6)])],
    "B": [items([(0, 0, 8)]), items([(1, 0, 6), (2, 0, 6)])],
    "C": [ALL],
}[VARIANT]
FIRST_H, NEXT_H = 68862, 71000

zin = zipfile.ZipFile(BASE)
header = zin.read("Contents/header.xml").decode("utf-8")
root = etree.fromstring(zin.read("Contents/section0.xml"))

# ---- header: all text black, new shapes --------------------------------------------
header = header.replace('textColor="#0000FF"', 'textColor="#000000"')


def clone_shape(kind, src_id, edits):
    """Append a copy of charPr/paraPr src_id with regex edits; return new id."""
    global header
    tag = {"char": ("charProperties", "charPr"), "para": ("paraProperties", "paraPr")}[kind]
    m = re.search(r'<hh:%s itemCnt="(\d+)">' % tag[0], header)
    new_id = int(m.group(1))
    body = re.search(r'<hh:%s id="%s" .*?</hh:%s>' % (tag[1], src_id, tag[1]), header, re.S).group(0)
    body = body.replace('<hh:%s id="%s" ' % (tag[1], src_id), '<hh:%s id="%d" ' % (tag[1], new_id), 1)
    for pat, rep in edits:
        body, n = re.subn(pat, rep, body)
        assert n >= 1, (pat, src_id)
    header = header.replace("</hh:%s>" % tag[0], body + "</hh:%s>" % tag[0], 1)
    header = header.replace(m.group(0), '<hh:%s itemCnt="%d">' % (tag[0], new_id + 1), 1)
    return str(new_id)


if VARIANT == "C":
    CP_BODY = clone_shape("char", "29", [(r'height="1300"', 'height="1200"')])
    CP_LABEL = clone_shape("char", "19", [(r'height="1300"', 'height="1200"')])
    PP_BODY = "50"
    LINE, PITCH = 1200, 1920
else:
    CP_BODY, CP_LABEL, PP_BODY = "29", "19", "50"
    LINE, PITCH = 1300, 2080
CP_HEAD, PP_HEAD = "19", "34"


# ---- helpers -------------------------------------------------------------------------
def text_of(p):
    return "".join("".join(t.itertext()) for r in p.findall(HP + "run") for t in r.findall(HP + "t"))


def new_para(pp, runs):
    p = etree.Element(HP + "p", id="2147483648", paraPrIDRef=pp, styleIDRef="0",
                      pageBreak="0", columnBreak="0", merged="0")
    for cp, text in runs:
        r = etree.SubElement(p, HP + "run", charPrIDRef=cp)
        etree.SubElement(r, HP + "t").text = text
    return p


def drop_lineseg(p):
    for lsa in p.findall(HP + "linesegarray"):
        p.remove(lsa)


def set_runs(p, runs):
    for r in p.findall(HP + "run"):
        p.remove(r)
    for k, (cp, text) in enumerate(runs):
        r = etree.Element(HP + "run", charPrIDRef=cp)
        etree.SubElement(r, HP + "t").text = text
        p.insert(k, r)
    drop_lineseg(p)


# ---- cover fixes ---------------------------------------------------------------------
top = root.findall(HP + "p")
cover = top[3]
fixes = {
    "학교폭력예방 및 해결을 위한 교육활동": "학교폭력 예방 및 해결을 위한 교육활동",
    "2. 학생 자치적인 학교폭력 예방 활동지도  ": "2. 학생 자치적인 학교폭력 예방 활동지도",
    "7. 학생의 인성 및 사회성 향상을 위한 활동 및 지도 ": "7. 학생의 인성 및 사회성 향상을 위한 활동 및 지도",
    "3. 점심, 방과 후 등 학교내 점검을 통한 학교폭력 발견 노력": "3. 점심, 방과 후 등 학교 내 점검을 통한 학교폭력 발견 노력",
}
done = set()
for p in cover.iter(HP + "p"):
    if p.find(".//" + HP + "tbl") is not None:
        continue
    txt = text_of(p)
    if txt in fixes:
        cp = p.find(HP + "run").get("charPrIDRef")
        set_runs(p, [(cp, fixes[txt])])
        done.add(txt)
    elif txt.startswith(" 학년 발달 특성"):
        set_runs(p, [("14", T.SUMMARY)])
        done.add("summary")
missing = [k for k in list(fixes) + ["summary"] if k not in done]
if missing:  # already fixed in the base, or the form changed: check the cover by eye
    print("cover text not found (skipped):", missing)

# ---- templates from the old detail pages ---------------------------------------------
outer_para = top[5]
assert outer_para.find(".//" + HP + "tbl").get("colCnt") == "2", "paragraph 5 is not the detail frame table"
right_sub = outer_para.find(".//" + HP + "tc[2]/" + HP + "subList")
title_tpl = right_sub.findall(HP + "p")[0]
assert text_of(title_tpl).strip().startswith("1. <학교 폭력 예방 활동>")
inner_para_tpl = right_sub.findall(HP + "p")[1]
inner_tbl_tpl = inner_para_tpl.find(".//" + HP + "tbl")
rows_tpl = inner_tbl_tpl.findall(HP + "tr")
head_tc_tpl = rows_tpl[0].find(HP + "tc")   # gray item header
body_tc_tpl = rows_tpl[1].find(HP + "tc")   # content cell

for p in top[5:]:
    root.remove(p)

ids = iter(range(2001800001, 2001800999))
zorders = iter(range(100, 999))


def make_tc(tpl, row, paras, height):
    tc = copy.deepcopy(tpl)
    sub = tc.find(HP + "subList")
    for p in sub.findall(HP + "p"):
        sub.remove(p)
    for p in paras:
        sub.append(p)
    tc.find(HP + "cellAddr").set("rowAddr", str(row))
    tc.find(HP + "cellSz").set("height", str(height))
    return tc


def body_height(n_lines):
    return n_lines * LINE + (n_lines - 1) * (PITCH - LINE) + 282


def inner_table(group):
    para = copy.deepcopy(inner_para_tpl)
    drop_lineseg(para)
    tbl = para.find(".//" + HP + "tbl")
    for tr in tbl.findall(HP + "tr"):
        tbl.remove(tr)
    cells = []
    for s, i in group:
        if VARIANT == "C":
            label, text = T.C[s][i]
            p = new_para(PP_BODY, [(CP_LABEL, " %s %s  " % (NUM[i], label)), (CP_BODY, text)])
            cells.append(make_tc(body_tc_tpl, len(cells), [p], body_height(1)))
        else:
            bullets = (T.A if VARIANT == "A" else T.B)[s][i]
            hp = new_para(PP_HEAD, [(CP_HEAD, "%s %s" % (NUM[i], T.NAMES[s][i]))])
            cells.append(make_tc(head_tc_tpl, len(cells), [hp], 1582))
            bps = [new_para(PP_BODY, [(CP_BODY, " - " + b)]) for b in bullets]
            cells.append(make_tc(body_tc_tpl, len(cells), bps, body_height(len(bullets))))
    if VARIANT == "C":  # one-line rows: more padding so the page breathes
        for tc in cells:
            tc.set("hasMargin", "1")
            m = tc.find(HP + "cellMargin")
            m.set("top", "390")
            m.set("bottom", "390")
    for tc in cells:
        tr = etree.SubElement(tbl, HP + "tr")
        tr.append(tc)
    tbl.set("rowCnt", str(len(cells)))
    tbl.set("id", str(next(ids)))
    tbl.set("zOrder", str(next(zorders)))
    tbl.find(HP + "sz").set("width", "41702")
    for tc in cells:
        tc.find(HP + "cellSz").set("width", "41702")
    tbl.find(HP + "sz").set("height", str(sum(int(tc.find(HP + "cellSz").get("height")) for tc in cells)))
    return para


def section_title(s):
    p = copy.deepcopy(title_tpl)
    runs = p.findall(HP + "run")
    runs[0].find(HP + "t").text = " %d. " % (s + 1)
    runs[1].find(HP + "t").text = T.SECTION_TITLES[s]
    drop_lineseg(p)
    return p


for page_no, page in enumerate(LAYOUT):
    para = copy.deepcopy(outer_para)
    drop_lineseg(para)
    para.set("pageBreak", "1" if page_no else "0")
    tbl = para.find(".//" + HP + "tbl")
    tbl.set("id", str(next(ids)))
    tbl.set("zOrder", str(next(zorders)))
    h = FIRST_H if page_no == 0 else NEXT_H
    tbl.find(HP + "sz").set("height", str(h))
    for tc in tbl.find(HP + "tr").findall(HP + "tc"):
        tc.find(HP + "cellSz").set("height", str(h - 488))
        for p in tc.find(HP + "subList").findall(HP + "p"):
            drop_lineseg(p)
    sub = tbl.find(HP + "tr").findall(HP + "tc")[1].find(HP + "subList")
    for p in sub.findall(HP + "p"):
        sub.remove(p)
    groups = []
    for s, i in page:
        if groups and groups[-1][0][0] == s:
            groups[-1].append((s, i))
        else:
            groups.append([(s, i)])
    for g in groups:
        if g[0][1] == 0:
            sub.append(section_title(g[0][0]))
        sub.append(inner_table(g))
    root.append(para)

# ---- write -----------------------------------------------------------------------------
section = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
new = {"Contents/header.xml": header.encode("utf-8"), "Contents/section0.xml": section}
with zipfile.ZipFile(DST, "w") as zout:
    for info in zin.infolist():
        zout.writestr(copy.copy(info), new.get(info.filename, zin.read(info.filename)),
                      compress_type=info.compress_type)
print("ok", VARIANT, "pages(detail)=%d" % len(LAYOUT), "body cp/pp", CP_BODY, PP_BODY)
