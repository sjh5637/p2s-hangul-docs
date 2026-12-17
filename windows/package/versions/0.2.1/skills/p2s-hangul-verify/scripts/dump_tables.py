"""HWPX 의 표를 줄·칸 글로 뽑는다(읽기만 한다). 글 없이 색만 칠한 칸은 ■ 로 보인다.

usage: python -X utf8 dump_tables.py <hwpx> [--fill]
  --fill  색칠된 칸마다 뒤에 {#RRGGBB} 를 붙인다(머리줄 색, 강조 칸 확인용).

쓰는 곳
- 한 문서 안 숫자·일정이 서로 맞는지 대조한다: 본문 시기 ↔ 추진 일정 표의 색칠된 달 ↔ 사업비 산출 근거 회수,
  시수표 합계 ↔ 차시표 줄 수 등. 일정 표는 머리줄(달 이름)과 ■ 위치를 맞춰 읽는다.
- 사용자가 고친 표를 그대로 옮겨 적어 보고할 때.
줄마다 표의 칸 수만큼 나오므로 열 위치가 머리줄과 맞는다. 병합 칸은 첫 칸에만 글이 나오고 가려진 자리는 〃 로 보인다.
표 안에 표가 있으면 바깥 표 줄에는 바깥 칸 글만 나오고 안쪽 표는 따로 나온다.
"""
import re
import sys
import zipfile

from lxml import etree as E

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"
HC = "{http://www.hancom.co.kr/hwpml/2011/core}"
WHITE = {None, "", "NONE", "#FFFFFF"}


def cell_text(tc):
    out = []
    for q in tc.find(HP + "subList").findall(HP + "p"):
        s = "".join("".join(t.itertext()) for r in q.findall(HP + "run") for t in r.findall(HP + "t"))
        s = " ".join(s.split())
        if s:
            out.append(s)
    return " / ".join(out)


def main(path, show_fill):
    with zipfile.ZipFile(path) as z:
        hdr = E.fromstring(z.read("Contents/header.xml"))
        names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                       key=lambda n: int(re.search(r"\d+", n).group()))
        secs = [(n, E.fromstring(z.read(n))) for n in names]
    fills = {}
    for bf in hdr.iter(HH + "borderFill"):
        wb = bf.find(".//" + HC + "winBrush")
        color = wb.get("faceColor") if wb is not None else None
        fills[bf.get("id")] = None if (color or "").upper() in WHITE else color

    n = 0
    for name, sec in secs:
        for t in sec.iter(HP + "tbl"):
            n += 1
            rows = {}
            for tc in t.findall(HP + "tr/" + HP + "tc"):
                a = tc.find(HP + "cellAddr")
                rows.setdefault(int(a.get("rowAddr")), []).append((int(a.get("colAddr")), tc))
            first = " ".join("".join(t.itertext()).split())[:24]
            nested = " (안에 표 있음)" if t.find(".//" + HP + "tbl") is not None else ""
            sec_no = re.search(r"\d+", name).group()
            print("\n=== 표 %d [구역 %s] %s줄×%s칸%s: %s" % (n, sec_no, t.get("rowCnt"), t.get("colCnt"), nested, first))
            nrow, ncol = int(t.get("rowCnt")), int(t.get("colCnt"))
            grid = [[None] * ncol for _ in range(nrow)]
            for r, cells in rows.items():
                for c, tc in cells:
                    s = cell_text(tc)
                    color = fills.get(tc.get("borderFillIDRef"))
                    if not s and color:
                        s = "■"
                    if show_fill and color:
                        s += "{%s}" % color
                    span = tc.find(HP + "cellSpan")
                    rs, cs = int(span.get("rowSpan")), int(span.get("colSpan"))
                    for dr in range(rs):
                        for dc in range(cs):
                            if r + dr < nrow and c + dc < ncol:
                                grid[r + dr][c + dc] = "〃"   # 병합으로 가려진 자리
                    grid[r][c] = s
            for r, row in enumerate(grid):
                print("  %2d: %s" % (r + 1, " | ".join("" if x is None else x for x in row)))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    main(args[0], "--fill" in sys.argv)
