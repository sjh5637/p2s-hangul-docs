"""HWPX 를 한글로 열기 전에, 한글이 못 열었던 실제 원인들을 정적으로 검사한다.

usage: python hwpx_doctor.py <file.hwpx> [--json]

종료 코드 0 = ERROR 없음(WARN 은 있을 수 있음), 1 = ERROR 있음, 2 = 파일을 읽지 못함.
이 검사를 통과해도 한글에서 열린다는 보장은 아니다. 반드시 hwp.py verify 로 실제로 연다.

검사 항목(괄호 안은 실제로 열림 실패를 낸 사례):
- zip: 첫 항목 mimetype·무압축·값, 필수 항목, 같은 이름 항목 중복(zip 'a' 로 덧붙이다 생김)
- XML: 모든 xml/hpf/rdf 엄격 파싱
- 구역 수: header.xml secCnt 와 실제 section 파일 수(부분 파일 조립 → "파일이 손상됨")
- itemCnt/fontCnt: header 목록 개수와 실제 자식 수(글자·문단·테두리 모양을 덧붙이고 개수를 안 고침)
- 모양 참조: charPrIDRef·paraPrIDRef·borderFillIDRef·styleIDRef 가 header 에 있는지
- 그림 참조: binaryItemIDRef 가 content.hpf manifest 에 있고 파일이 실제로 있는지
- 구역 등록: section 파일이 manifest·spine 에 있는지, container.rdf 를 쓰면 거기도 있는지
- run 안 run(표·그림을 넣다 run 을 겹침), run 밖 표·그림(한글이 조용히 무시하거나 실패)
- 빈 subList: 문단 없는 글상자·칸(Open 중 RPC 오류로 한글 종료)
- 낡은 줄 배치: 문단 글이 줄었는데 linesegarray textpos 가 글 길이보다 큼(Open=False)
- zip 항목 메타(create_system)가 한글 저장본(11)과 다름: 경고만(단독 원인은 미확인)
"""
import json
import re
import sys
import zipfile
from collections import defaultdict

from lxml import etree

CONTROL_TAGS = {"tbl", "pic", "container", "rect", "ellipse", "arc", "polygon", "curve", "connectLine",
                "line", "ole", "equation", "textart", "video", "chart"}
SECTION_RE = re.compile(r"Contents/section(\d+)\.xml$")
MASTER_RE = re.compile(r"Contents/masterpage\d+\.xml$")
REF_KINDS = {"charPrIDRef": "charPr", "paraPrIDRef": "paraPr", "borderFillIDRef": "borderFill",
             "styleIDRef": "style"}


def local(el):
    return etree.QName(el).localname


def elements(el):
    return [c for c in el if isinstance(c.tag, str)]


def utf16_len(s):
    return len(s.encode("utf-16-le")) // 2 if s else 0


class Report:
    def __init__(self):
        self.groups = defaultdict(list)
        self.levels = {}

    def add(self, level, code, msg):
        self.levels[code] = level
        self.groups[code].append(msg)

    def errors(self):
        return sum(1 for c, lv in self.levels.items() if lv == "ERROR")

    def as_list(self):
        return [{"level": self.levels[c], "code": c, "count": len(m), "examples": m[:5]}
                for c, m in self.groups.items()]

    def print(self):
        for item in sorted(self.as_list(), key=lambda i: (i["level"] != "ERROR", i["code"])):
            more = f" (외 {item['count'] - len(item['examples'])}건)" if item["count"] > len(item["examples"]) else ""
            print(f"{item['level']} [{item['code']}] {item['count']}건{more}")
            for m in item["examples"]:
                print(f"    - {m}")
        n_err = self.errors()
        n_warn = len(self.levels) - n_err
        print("OK" if not n_err else f"ERROR {n_err}종", f"(경고 {n_warn}종)" if n_warn else "")


def paragraph_text_len(p):
    """문단의 글자 수(UTF-16). 표·그림 같은 조판 부호가 있으면 None(계산 안 함)."""
    total = 0
    for run in p:
        if not isinstance(run.tag, str) or local(run) != "run":
            continue
        for child in elements(run):
            name = local(child)
            if name == "t":
                total += utf16_len(child.text)
                for sub in elements(child):
                    total += 1 + utf16_len(sub.tail)
            elif name in ("secPr", "ctrl") or name in CONTROL_TAGS:
                return None
            else:
                return None
    return total


def check(path):
    r = Report()
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        r.add("ERROR", "zip", f"zip 으로 열 수 없음: {exc}")
        return r
    infos = z.infolist()
    names = [i.filename for i in infos]

    # --- zip 구조 ---
    if not infos or infos[0].filename != "mimetype":
        r.add("ERROR", "mimetype-first", f"첫 항목이 mimetype 이 아님: {infos[0].filename if infos else '(비어 있음)'}")
    elif infos[0].compress_type != zipfile.ZIP_STORED:
        r.add("ERROR", "mimetype-stored", "mimetype 이 압축돼 있음(무압축이어야 함)")
    if "mimetype" in names and z.read("mimetype").strip() != b"application/hwp+zip":
        r.add("ERROR", "mimetype-value", f"mimetype 값이 다름: {z.read('mimetype')[:40]!r}")
    for req in ("version.xml", "META-INF/container.xml", "Contents/header.xml", "Contents/content.hpf"):
        if req not in names:
            r.add("ERROR", "missing-entry", f"필수 항목 없음: {req}")
    seen = set()
    for n in names:
        if n in seen:
            r.add("ERROR", "duplicate-entry", f"같은 이름 항목이 두 번 있음: {n}")
        seen.add(n)
    systems = {i.create_system for i in infos}
    if systems != {11}:
        r.add("WARN", "zip-meta", f"zip 항목 create_system 값 {sorted(systems)} (한글 저장본은 11)")

    # --- XML 파싱 ---
    trees = {}
    for n in dict.fromkeys(names):
        if n.endswith((".xml", ".hpf", ".rdf")):
            try:
                trees[n] = etree.fromstring(z.read(n))
            except etree.XMLSyntaxError as exc:
                r.add("ERROR", "xml-parse", f"{n}: {exc}")
    sections = sorted((n for n in trees if SECTION_RE.search(n)), key=lambda n: int(SECTION_RE.search(n).group(1)))
    body_parts = sections + sorted(n for n in trees if MASTER_RE.search(n))

    # --- content.hpf ---
    manifest, spine = {}, []
    hpf = trees.get("Contents/content.hpf")
    if hpf is not None:
        for el in hpf.iter():
            if not isinstance(el.tag, str):
                continue
            if local(el) == "item":
                manifest[el.get("id")] = el.get("href") or ""
            elif local(el) == "itemref":
                spine.append(el.get("idref"))
    hrefs = set(manifest.values())
    for item_id, href in manifest.items():
        if href and href not in names:
            r.add("ERROR", "manifest-missing-file", f"manifest 항목 {item_id} 의 파일이 없음: {href}")
    spine_hrefs = {manifest.get(i) for i in spine}
    for s in sections:
        if s not in hrefs:
            r.add("ERROR", "section-not-in-manifest", f"{s} 가 content.hpf manifest 에 없음")
        elif s not in spine_hrefs:
            r.add("ERROR", "section-not-in-spine", f"{s} 가 content.hpf spine 에 없음")
    rdf = trees.get("META-INF/container.rdf")
    if rdf is not None:
        rdf_text = etree.tostring(rdf, encoding="unicode")
        if "section" in rdf_text:
            for s in sections:
                if s.split("/")[-1] not in rdf_text:
                    r.add("WARN", "section-not-in-rdf", f"{s} 가 META-INF/container.rdf 에 없음")

    # --- header ---
    ids = defaultdict(set)
    head = trees.get("Contents/header.xml")
    if head is not None:
        sec_cnt = head.get("secCnt")
        if sec_cnt is not None and sec_cnt.isdigit() and int(sec_cnt) != len(sections):
            r.add("ERROR", "secCnt", f"header secCnt={sec_cnt}, 실제 section 파일 {len(sections)}개")
        for el in head.iter():
            if not isinstance(el.tag, str):
                continue
            for attr in ("itemCnt", "fontCnt"):
                val = el.get(attr)
                if val is not None and val.isdigit():
                    actual = len(elements(el))
                    if int(val) != actual:
                        r.add("ERROR", "item-count", f"header {local(el)} {attr}={val}, 실제 {actual}개")
            name = local(el)
            if name in ("charPr", "paraPr", "borderFill", "style") and el.get("id") is not None:
                ids[name].add(el.get("id"))

    # --- 본문(section, masterpage) ---
    for part in body_parts:
        root = trees[part]
        for el in root.iter():
            if not isinstance(el.tag, str):
                continue
            name = local(el)
            parent = el.getparent()
            pname = local(parent) if parent is not None and isinstance(parent.tag, str) else ""
            if name == "run" and any(local(c) == "run" for c in elements(el)):
                r.add("ERROR", "run-in-run", f"{part}: run 안에 run 이 있음")
            if name in CONTROL_TAGS and pname not in ("run", "container"):
                r.add("ERROR", "control-outside-run", f"{part}: {name} 이 run 밖({pname} 아래)에 있음")
            if name == "subList" and not any(local(c) == "p" for c in elements(el)):
                r.add("ERROR", "empty-subList", f"{part}: 문단이 하나도 없는 subList(빈 글상자·칸) — 빈 hp:p 하나를 넣는다")
            if head is not None:
                for attr, kind in REF_KINDS.items():
                    val = el.get(attr)
                    if val is not None and val not in ids[kind]:
                        r.add("ERROR", "missing-style-ref", f"{part}: {attr}={val} 이 header 에 없음")
            bid = el.get("binaryItemIDRef")
            if bid is not None and bid not in manifest:
                r.add("ERROR", "missing-binary", f"{part}: binaryItemIDRef={bid} 가 manifest 에 없음")
            if name == "p":
                lsa = next((c for c in elements(el) if local(c) == "linesegarray"), None)
                if lsa is None:
                    continue
                length = paragraph_text_len(el)
                if length is None:
                    continue
                positions = [int(s.get("textpos", "0")) for s in elements(lsa) if s.get("textpos", "").isdigit()]
                if positions and max(positions) > length:
                    snippet = "".join(el.itertext())[:20]
                    r.add("ERROR", "stale-lineseg",
                          f"{part}: 글 {length}자인데 줄 배치 textpos={max(positions)} — 고친 문단의 linesegarray 를 지운다 ({snippet!r})")
    return r


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    report = check(argv[0])
    if "--json" in argv:
        print(json.dumps({"file": argv[0], "errors": report.errors(), "items": report.as_list()},
                         ensure_ascii=False, indent=2))
    else:
        report.print()
    if report.levels.get("zip") == "ERROR":
        return 2
    return 1 if report.errors() else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
