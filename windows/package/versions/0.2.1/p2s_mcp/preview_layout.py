"""PDF 쪽에서 표·칸·줄·낱말·그림 위치를 뽑아 미리보기 창이 쓸 수 있게 한다."""

import re
import statistics
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pymupdf

MM = 25.4 / 72
_WS = re.compile(r"\s+")

# 선으로 상자 찾기(PyMuPDF가 표로 치지 않는 1칸 상자·점선 상자). 단위 pt
LINE_MIN = 20.0             # 상자 변으로 볼 가장 짧은 선
DOT_MAX = 2.5               # 이보다 작은 그림 조각은 점선의 점(또는 조각)
GAP = 4.5                   # 점선·조각난 선을 이을 때 허용하는 틈
SAME = 0.8                  # 같은 높이(가로선)·같은 가로 위치(세로선)로 볼 차이
TOL = 1.5                   # 변이 맞닿았다고 볼 거리
CORNER = GAP                # 모서리에서 두 변이 만난다고 볼 거리(점선은 모서리 앞에서 2pt쯤 끊긴다)
BOX_MIN_W, BOX_MIN_H = 40.0, 20.0


def _squash(text: str) -> str:
    return " ".join(text.split())


def _strip(text: str) -> str:
    return _WS.sub("", text)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _cell_text(tc) -> str:
    return "".join(el.text or "" for el in tc.iter() if _local(el.tag) == "t")


def _walk_tables(node, out: list) -> None:
    """바깥 표만 문서 순서대로 모은다(표 안의 표는 따로 세지 않는다)."""
    for child in node:
        if _local(child.tag) == "tbl":
            out.append(child)
        else:
            _walk_tables(child, out)


def hwpx_table_heads(hwpx: Path) -> list[str]:
    """문서 순서대로 표마다 첫 줄 칸 글(공백 없앤 것)."""
    heads: list[str] = []
    with zipfile.ZipFile(hwpx) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)]
        names.sort(key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        for name in names:
            root = ElementTree.fromstring(z.read(name))
            tables: list = []
            _walk_tables(root, tables)
            for tbl in tables:
                first_tr = next((el for el in tbl if _local(el.tag) == "tr"), None)
                texts = []
                if first_tr is not None:
                    texts = [_strip(_cell_text(tc)) for tc in first_tr if _local(tc.tag) == "tc"]
                heads.append("".join(texts))
    return heads


def _lines_of_words(words: list) -> list[list]:
    """낱말을 줄 단위로 묶는다. 세로 가운데가 낱말 높이 중앙값의 절반보다 덜 다르면 같은 줄."""
    if not words:
        return []
    med = statistics.median(w[3] - w[1] for w in words)
    tol = max(med / 2, 1.0)
    ordered = sorted(words, key=lambda w: (w[1] + w[3]) / 2)
    lines: list[list] = []
    ref = None
    for w in ordered:
        cy = (w[1] + w[3]) / 2
        if ref is None or cy - ref >= tol:
            lines.append([w])
            ref = cy
        else:
            lines[-1].append(w)
    return lines


def _join(segs: list) -> list:
    """(고정 좌표, 시작, 끝) 조각들을 같은 줄끼리 이어 붙이고 LINE_MIN보다 짧은 것은 버린다."""
    groups: list[list] = []
    for s in sorted(segs):
        if groups and s[0] - groups[-1][-1][0] <= SAME:
            groups[-1].append(s)
        else:
            groups.append([s])
    out = []
    for g in groups:
        pos = sum(s[0] for s in g) / len(g)
        g.sort(key=lambda s: s[1])
        a, b = g[0][1], g[0][2]
        for s in g[1:]:
            if s[1] - b <= GAP:
                b = max(b, s[2])
                continue
            if b - a >= LINE_MIN:
                out.append((pos, a, b))
            a, b = s[1], s[2]
        if b - a >= LINE_MIN:
            out.append((pos, a, b))
    return out


def _segments(page: pymupdf.Page) -> tuple[list, list]:
    """쪽의 가로선 [(y, x0, x1)]과 세로선 [(x, y0, y1)]. 점선(작은 점·짧은 조각)은 이어 붙인다."""
    hs, vs = [], []
    for d in page.get_drawings():
        r = d["rect"]
        if max(r.width, r.height) <= DOT_MAX:
            cx, cy = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
            hs.append((cy, r.x0, r.x1))
            vs.append((cx, r.y0, r.y1))
            continue
        for it in d["items"]:
            if it[0] == "l":
                p, q = it[1], it[2]
                if abs(p.y - q.y) <= SAME:
                    hs.append(((p.y + q.y) / 2, min(p.x, q.x), max(p.x, q.x)))
                elif abs(p.x - q.x) <= SAME:
                    vs.append(((p.x + q.x) / 2, min(p.y, q.y), max(p.y, q.y)))
            elif it[0] == "re":
                q = pymupdf.Rect(it[1])
                if q.height <= TOL:
                    hs.append(((q.y0 + q.y1) / 2, q.x0, q.x1))
                elif q.width <= TOL:
                    vs.append(((q.x0 + q.x1) / 2, q.y0, q.y1))
                else:
                    hs += [(q.y0, q.x0, q.x1), (q.y1, q.x0, q.x1)]
                    vs += [(q.x0, q.y0, q.y1), (q.x1, q.y0, q.y1)]
    return _join(hs), _join(vs)


def _rows(hs: list) -> list:
    """같은 높이의 가로선을 묶는다: [(y, [(x0, x1), ...])]."""
    rows: list = []
    for y, a, b in sorted(hs):
        if rows and y - rows[-1][0] <= SAME:
            rows[-1][1].append((a, b))
        else:
            rows.append((y, [(a, b)]))
    return rows


def _closed(segs: list, y: float, a: float, b: float, bridges: list) -> bool:
    """높이 y의 가로선들이 a~b를 빈틈없이 덮는지. 이미 찾은 표가 그 높이에 걸쳐 앉아 메운 틈은 이어진 것으로 본다
    (동의서처럼 제목 칸이 상자 윗변에 걸친 모양)."""
    spans = sorted([s for s in segs] + [(r.x0, r.x1) for r in bridges if r.y0 - TOL <= y <= r.y1 + TOL])
    spans = [s for s in spans if s[1] >= a - CORNER]
    if not spans or spans[0][0] > a + CORNER:
        return False
    reach = spans[0][1]
    for s0, s1 in spans[1:]:
        if s0 > reach + GAP:
            break
        reach = max(reach, s1)
    return reach >= b - CORNER


def _boxes(hs: list, vs: list, bridges: list = ()) -> list:
    """네 변이 다 그려진 상자. 다른 상자 안에 든 것은 뺀다(못 찾은 격자 표는 바깥 상자 하나로).
    bridges: 이미 찾은 표의 자리. 상자 변의 끊긴 틈을 메운 것으로 본다."""
    found = []
    rows = _rows(hs)
    for ty, tsegs in rows:
        for by, bsegs in rows:
            if by - ty < BOX_MIN_H:
                continue
            sides = sorted({round(v[0], 1) for v in vs if v[1] <= ty + CORNER and v[2] >= by - CORNER})
            touch = [x for x in sides if any(a - CORNER <= x <= b + CORNER for a, b in tsegs)
                     and any(a - CORNER <= x <= b + CORNER for a, b in bsegs)]
            for i, left in enumerate(touch):
                for right in reversed(touch[i + 1:]):  # 바깥 쪽 오른변부터
                    if right - left < BOX_MIN_W:
                        break
                    if _closed(tsegs, ty, left, right, bridges) and _closed(bsegs, by, left, right, bridges):
                        box = (left, round(ty, 1), right, round(by, 1))
                        if box not in found:
                            found.append(box)
                        break

    def inside(a, b):
        return a != b and b[0] <= a[0] + TOL and b[1] <= a[1] + TOL and b[2] >= a[2] - TOL and b[3] >= a[3] - TOL

    return [pymupdf.Rect(a) for a in found if not any(inside(a, b) for b in found)]


def warm_up() -> None:
    """표 찾기가 처음에 불러오는 것(레이아웃 분석기 → numpy·onnxruntime)을 미리 불러 둔다.
    MCP 서버는 표준 입력을 읽기 시작하기 전에 이것을 부른다. Windows에서는 다른 스레드가 표준 입력을 기다리는 중에
    C 확장을 처음 불러오면 다음 요청이 올 때까지 멈춘다(2026-11-29 실측: 서버를 켠 뒤 첫 미리보기가 2~6분 멈춤).
    0.4초쯤 걸린다. 실패해도 서버는 그대로 켠다."""
    try:
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((72, 72), "warm up")
            page.draw_rect(pymupdf.Rect(50, 100, 300, 200))
            page.find_tables()
            page.find_tables(use_layout=False)
    except Exception:
        pass


def _overlap(a, b) -> float:
    """두 사각형이 겹친 넓이 ÷ 작은 쪽 넓이."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / small if w > 0 and h > 0 and small > 0 else 0.0


def _ncells(t) -> int:
    return sum(1 for row in t.rows for c in row.cells if c is not None)


def _find_tables(page: pymupdf.Page) -> list:
    """레이아웃 분석기가 찾은 표(테두리가 흐린 표도 잡는다)에 선으로 찾은 표를 보탠다.
    분석기는 '표 없음'이라고 본 쪽의 선 표를 버리므로(예: 윗줄 2칸·아랫줄 병합 1칸 표) 선으로도 찾는다.
    둘 다 같은 표를 찾았으면 칸이 더 많은 쪽을 쓴다(분석기가 빈 줄을 합쳐 줄 수를 덜 셀 때가 있다)."""
    picked = list(page.find_tables().tables)
    for t in page.find_tables(use_layout=False).tables:
        same = [u for u in picked if _overlap(t.bbox, u.bbox) >= 0.5]
        if not same:
            picked.append(t)
        elif all(_ncells(t) > _ncells(u) for u in same):
            picked = [u for u in picked if all(u is not s for s in same)] + [t]
    picked.sort(key=lambda t: (round(t.bbox[1]), t.bbox[0]))
    return picked


def page_layout(page: pymupdf.Page) -> dict:
    W, H = page.rect.width, page.rect.height

    def f(r):
        return [round(r[0] / W, 5), round(r[1] / H, 5), round(r[2] / W, 5), round(r[3] / H, 5)]

    def fx(x0, x1):
        return [round(x0 / W, 5), round(x1 / W, 5)]

    def mm(v):
        return round(v * MM)

    tabs = _find_tables(page)
    tables, cells = [], []
    for ti, t in enumerate(tabs, 1):
        names = []
        if t.rows:
            for cb in t.rows[0].cells:
                names.append("" if cb is None else _squash(page.get_textbox(pymupdf.Rect(cb))))
        cols = []  # 칸 번호(1부터) - 1 자리에 그 열의 가로 범위. 칸이 하나도 없는 열은 None
        for ci in range(t.col_count):
            xs = [row.cells[ci] for row in t.rows if ci < len(row.cells) and row.cells[ci] is not None]
            cols.append(fx(min(c[0] for c in xs), max(c[2] for c in xs)) if xs else None)
        tables.append({"t": ti, "b": f(t.bbox), "rows": [f(r.bbox) for r in t.rows], "cols": cols,
                       "head": " | ".join(n for n in names if n)[:80], "col_names": names, "doc": None})
        for ri, row in enumerate(t.rows, 1):
            for ci, cb in enumerate(row.cells, 1):
                if cb is None:
                    continue
                cells.append({"t": ti, "r": ri, "c": ci, "b": f(cb),
                              "x": _squash(page.get_textbox(pymupdf.Rect(cb)))})

    tboxes = [pymupdf.Rect(t.bbox) for t in tabs]
    # PyMuPDF가 표로 치지 않는 1칸 상자·점선 상자는 선으로 찾아 칸 하나짜리 표로 더한다.
    # 대부분이 이미 찾은 표인 상자는 뺀다. 상자 칸은 목록 맨 앞에 두어 화면에서 다른 칸·글 줄 밑에 깔리게 한다
    # (상자 안의 작은 표 칸이나 글 줄 하나도 누를 수 있게). 상자 안 글 줄은 그대로 둔다
    box_cells = []
    for r in _boxes(*_segments(page), bridges=tboxes):
        if any((r & tb).get_area() >= 0.5 * r.get_area() for tb in tboxes):
            continue
        ti = len(tables) + 1
        text = _squash(page.get_textbox(r))
        tables.append({"t": ti, "b": f(r), "rows": [f(r)], "cols": [fx(r.x0, r.x1)], "head": text[:80],
                       "col_names": [text[:40]], "doc": None})
        box_cells.append({"t": ti, "r": 1, "c": 1, "b": f(r), "x": text})
    cells = box_cells + cells

    lines = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        for ln in b["lines"]:
            txt = "".join(s["text"] for s in ln["spans"]).strip()
            if not txt:
                continue
            r = pymupdf.Rect(ln["bbox"])
            c = pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
            if any(c in tb for tb in tboxes):
                continue
            lines.append({"b": f(r), "x": txt, "top": mm(r.y0)})

    raw_words = page.get_text("words")
    words = []
    for line in _lines_of_words(raw_words):
        for w in sorted(line, key=lambda w: w[0]):
            words.append({"b": f(w[:4]), "x": w[4], "k": f"{w[5]}.{w[6]}"})

    imgs = []
    for im in page.get_image_info():
        r = pymupdf.Rect(im["bbox"])
        cy = (r.y0 + r.y1) / 2
        same = sorted((w for w in raw_words if abs((w[1] + w[3]) / 2 - cy) < 12 and w[0] >= r.x1 - 2),
                      key=lambda w: w[0])
        imgs.append({"b": f(r), "w": mm(r.width), "h": mm(r.height), "top": mm(r.y0), "left": mm(r.x0),
                     "near": " ".join(w[4] for w in same)[:60]})
    return {"tables": tables, "cells": cells, "lines": lines, "words": words, "imgs": imgs}


def assign_doc_numbers(pages: list[dict], heads: list[str]) -> None:
    """PDF 표를 문서 전체 표 번호(1부터)에 맞춘다. 못 맞추면 None."""
    ptr = 0
    last = None  # 가장 최근에 번호를 준 한글 표 위치(0부터)

    def same(h: str, head: str, cut: bool) -> bool:
        return h.startswith(head) if cut else h == head

    for page in pages:
        for i, tab in enumerate(page.get("tables", [])):
            raw = tab.get("head", "")
            head = _strip(raw.replace("|", ""))
            cut = len(raw) >= 80  # 80자에서 잘린 머리줄은 앞부분만 맞춘다
            if i == 0 and last is not None and same(heads[last], head, cut):
                tab["doc"] = last + 1  # 머리줄이 반복된 나뉜 표
                continue
            found = next((j for j in range(ptr, len(heads)) if same(heads[j], head, cut)), None)
            if found is None:
                tab["doc"] = None
                continue
            tab["doc"] = found + 1
            last = found
            ptr = found + 1
