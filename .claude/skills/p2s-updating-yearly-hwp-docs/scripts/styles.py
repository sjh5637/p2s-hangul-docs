"""Summarize table geometry, char/para shapes used in a HWPX (read-only)."""
import re, sys, zipfile
from lxml import etree
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"
HC = "{http://www.hancom.co.kr/hwpml/2011/core}"
z = zipfile.ZipFile(sys.argv[1])
root = etree.fromstring(z.read("Contents/section0.xml"))
head = etree.fromstring(z.read("Contents/header.xml"))
used_cp, used_pp = set(), set()
for p in root.iter(HP + "p"):
    used_pp.add(p.get("paraPrIDRef"))
    for r in p.findall(HP + "run"):
        used_cp.add(r.get("charPrIDRef"))
fonts = {}
for ff in head.iter(HH + "fontface"):
    if ff.get("lang") == "HANGUL":
        for f in ff.findall(HH + "font"):
            fonts[f.get("id")] = f.get("face")
print("== charPr")
for c in head.iter(HH + "charPr"):
    if c.get("id") in used_cp:
        fr = c.find(HH + "fontRef")
        ratio = c.find(HH + "ratio"); sp = c.find(HH + "spacing")
        print(c.get("id"), "h=", c.get("height"), c.get("textColor"), "bold" if c.find(HH + "bold") is not None else "", "font=", fonts.get(fr.get("hangul")), "ratio=", ratio.get("hangul"), "spacing=", sp.get("hangul"))
print("== paraPr")
for p in head.iter(HH + "paraPr"):
    if p.get("id") in used_pp:
        ls = p.find(".//" + HH + "lineSpacing")
        mg = p.find(".//" + HH + "margin")
        vals = {}
        if mg is not None:
            for k in mg:
                vals[etree.QName(k).localname] = k.get("value")
        al = p.find(HH + "align")
        print(p.get("id"), "ls=", ls.get("type"), ls.get("value"), "align=", al.get("horizontal"), vals)
print("== tables")
for t in root.iter(HP + "tbl"):
    sz = t.find(HP + "sz")
    first = "".join(t.itertext()).strip()[:24]
    print("TBL", t.get("id"), "rows", t.get("rowCnt"), "cols", t.get("colCnt"), "sz", sz.get("width"), sz.get("height"), "pageBreak", t.get("pageBreak"), "bf", t.get("borderFillIDRef"), "|", first)
    for tr in t.findall(HP + "tr"):
        for tc in tr.findall(HP + "tc"):
            a = tc.find(HP + "cellAddr"); s = tc.find(HP + "cellSz"); m = tc.find(HP + "cellMargin")
            sub = tc.find(HP + "subList")
            ps = sub.findall(HP + "p")
            txt = "".join("".join(x.itertext()) for p in ps for r in p.findall(HP + "run") for x in r.findall(HP + "t"))[:22]
            print("   r%s c%s h=%s w=%s bf=%s va=%s margin=%s/%s/%s/%s np=%d pp=%s | %s" % (a.get("rowAddr"), a.get("colAddr"), s.get("height"), s.get("width"), tc.get("borderFillIDRef"), sub.get("vertAlign"), m.get("left"), m.get("right"), m.get("top"), m.get("bottom"), len(ps), ",".join(p.get("paraPrIDRef") for p in ps)[:40], txt))
