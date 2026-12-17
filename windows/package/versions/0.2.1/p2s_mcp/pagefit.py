"""쪽마다 본문 아래에 남은 공간(mm). 한글이 내보낸 PDF와 그 HWPX의 쪽 설정으로 잰다."""

import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pymupdf

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HWPUNIT_PER_MM = 283.465
MM_PER_PT = 25.4 / 72
SLACK_MM = 2  # 본문 아래 끝보다 이만큼 더 내려간 것까지는 본문으로 본다. 그보다 아래는 꼬리말·쪽 테두리


def body_bottom_mm(hwpx: Path) -> float:
    """본문 아래 끝(쪽 위에서 잰 mm). 첫 쪽 설정의 쪽 높이 − 아래 여백 − 꼬리말 여백."""
    with zipfile.ZipFile(hwpx) as z:
        root = ET.fromstring(z.read("Contents/section0.xml"))
    page_pr = next(root.iter(HP + "pagePr"), None)
    margin = page_pr.find(HP + "margin") if page_pr is not None else None
    if page_pr is None or margin is None:
        raise ValueError(f"쪽 설정(여백)을 찾지 못했어요: {hwpx}")
    height = int(page_pr.get("height"))
    bottom = int(margin.get("bottom", "0"))
    footer = int(margin.get("footer", "0"))
    return (height - bottom - footer) / HWPUNIT_PER_MM


def _drawing_bottoms(page: pymupdf.Page) -> list[float]:
    """선·상자·채운 면의 아래 끝(pt). 잘라 내기(clip) 안에서 그린 것은 보이는 부분의 아래 끝까지만 센다.
    한글은 그러데이션 채우기를 큰 사각형 수십 개로 그리고 띠 모양으로 잘라 내므로, 잘라 내기를 무시하면
    쪽 아래까지 내려간 것으로 잘못 잰다(2026-11-28 실제 평가서에서 확인).
    PyMuPDF의 extended 목록에서 level n인 clip·group 뒤의 level n+1 이상 항목이 그 안에 든다."""
    scopes: list[tuple[int, pymupdf.Rect | None]] = []  # (level, 잘라 낸 사각형. group이면 None)
    bottoms = []
    for item in page.get_drawings(extended=True):
        level = item.get("level", 0)
        while scopes and scopes[-1][0] >= level:
            scopes.pop()
        kind = item.get("type")
        if kind in ("clip", "group"):
            scopes.append((level, pymupdf.Rect(item["scissor"]) if kind == "clip" else None))
            continue
        r = item["rect"]
        x0, y0, x1, y1 = r.x0, r.y0, r.x1, r.y1  # 가로선·세로선은 넓이가 0이라 Rect 교집합 대신 직접 잰다
        for _, clip in scopes:
            if clip is not None:
                x0, y0, x1, y1 = max(x0, clip.x0), max(y0, clip.y0), min(x1, clip.x1), min(y1, clip.y1)
        if x0 <= x1 and y0 <= y1:
            bottoms.append(y1)
    return bottoms


def content_bottom_mm(page: pymupdf.Page, limit_mm: float) -> float:
    """글 블록·선과 상자(표 테두리 등)·그림의 아래 끝 중 limit_mm + 2 이하인 것의 최댓값(mm).
    그보다 아래에 있는 것(쪽 번호, 쪽 테두리 같은 바깥 선)은 뺀다. 잘라 낸 그림은 보이는 부분만 센다.
    아무것도 없으면 0."""
    cutoff = limit_mm + SLACK_MM
    bottoms = [b[3] for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    bottoms += _drawing_bottoms(page)
    bottoms += [info["bbox"][3] for info in page.get_image_info()]
    found = [y * MM_PER_PT for y in bottoms]
    return max((mm for mm in found if mm <= cutoff), default=0.0)


def room_by_page(pdf: Path, hwpx: Path) -> list[float]:
    """쪽마다 본문 아래 끝 − 내용 아래 끝(mm, 소수 1자리). 음수면 본문 아래 끝을 조금 넘었다."""
    limit = body_bottom_mm(hwpx)
    with pymupdf.open(pdf) as doc:
        return [round(limit - content_bottom_mm(page, limit), 1) for page in doc]
