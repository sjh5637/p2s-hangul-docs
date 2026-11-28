"""PDF 쪽에서 표·칸·줄·낱말·그림 위치를 뽑아 미리보기 창이 쓸 수 있게 한다."""

import re
import statistics
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pymupdf

MM = 25.4 / 72
_WS = re.compile(r"\s+")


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


def page_layout(page: pymupdf.Page) -> dict:
    W, H = page.rect.width, page.rect.height

    def f(r):
        return [round(r[0] / W, 5), round(r[1] / H, 5), round(r[2] / W, 5), round(r[3] / H, 5)]

    def fx(x0, x1):
        return [round(x0 / W, 5), round(x1 / W, 5)]

    def mm(v):
        return round(v * MM)

    tabs = page.find_tables().tables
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
