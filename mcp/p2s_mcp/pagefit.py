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


def content_bottom_mm(page: pymupdf.Page, limit_mm: float) -> float:
    """글 블록·선과 상자(표 테두리 등)·그림의 아래 끝 중 limit_mm + 2 이하인 것의 최댓값(mm).
    그보다 아래에 있는 것(쪽 번호, 쪽 테두리 같은 바깥 선)은 뺀다. 아무것도 없으면 0."""
    cutoff = limit_mm + SLACK_MM
    bottoms = [b[3] for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    bottoms += [d["rect"].y1 for d in page.get_drawings()]
    bottoms += [info["bbox"][3] for info in page.get_image_info()]
    found = [y * MM_PER_PT for y in bottoms]
    return max((mm for mm in found if mm <= cutoff), default=0.0)


def room_by_page(pdf: Path, hwpx: Path) -> list[float]:
    """쪽마다 본문 아래 끝 − 내용 아래 끝(mm, 소수 1자리). 음수면 본문 아래 끝을 조금 넘었다."""
    limit = body_bottom_mm(hwpx)
    with pymupdf.open(pdf) as doc:
        return [round(limit - content_bottom_mm(page, limit), 1) for page in doc]
