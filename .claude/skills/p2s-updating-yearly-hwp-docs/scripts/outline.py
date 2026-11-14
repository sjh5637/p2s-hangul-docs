"""Print paragraph outline of a HWPX section0.xml (read-only)."""
import sys
from lxml import etree

NS = {"hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
      "hs": "http://www.hancom.co.kr/hwpml/2011/section"}
HP = "{%s}" % NS["hp"]

if sys.argv[1].endswith(".hwpx"):
    import zipfile
    root = etree.fromstring(zipfile.ZipFile(sys.argv[1]).read("Contents/section0.xml"))
else:
    root = etree.parse(sys.argv[1]).getroot()
show_all = len(sys.argv) > 2


def own_text(p):
    out = []
    for run in p.findall(HP + "run"):
        for t in run.findall(HP + "t"):
            out.append("".join(t.itertext()))
    return "".join(out)


def runs(p):
    return ",".join(r.get("charPrIDRef") for r in p.findall(HP + "run"))


def walk(p, depth, path):
    tbls = p.findall(".//" + HP + "tbl")
    pics = p.findall(".//" + HP + "pic")
    direct_tbl = [t for r in p.findall(HP + "run") for t in r.findall(HP + "tbl")]
    txt = own_text(p)
    tag = ""
    if direct_tbl:
        t = direct_tbl[0]
        tag = f" [TBL {t.get('rowCnt')}x{t.get('colCnt')} id={t.get('id')}]"
    if pics and not direct_tbl:
        tag += f" [PIC x{len(pics)}]"
    lsa = " L" if p.find(HP + "linesegarray") is not None else ""
    print(f"{'  ' * depth}{path} id={p.get('id')} pp={p.get('paraPrIDRef')} cp={runs(p)} pb={p.get('pageBreak')}{lsa}{tag} | {txt[:70]}")
    for t in direct_tbl:
        for tr_i, tr in enumerate(t.findall(HP + "tr")):
            for tc in tr.findall(HP + "tc"):
                addr = tc.find(HP + "cellAddr")
                span = tc.find(HP + "cellSpan")
                sz = tc.find(HP + "cellSz")
                key = f"{path}/c{addr.get('rowAddr')},{addr.get('colAddr')}"
                print(f"{'  ' * (depth + 1)}CELL {key} span={span.get('rowSpan')}x{span.get('colSpan')} sz={sz.get('width')}x{sz.get('height')}")
                for i, cp in enumerate(tc.find(HP + "subList").findall(HP + "p")):
                    walk(cp, depth + 2, f"{key}/p{i}")


for i, p in enumerate(root.findall(HP + "p")):
    walk(p, 0, f"P{i}")
