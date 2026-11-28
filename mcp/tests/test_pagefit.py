"""쪽 남은 공간(pagefit) 시험."""

import xml.etree.ElementTree as ET
import zipfile

import pymupdf
import pytest

from p2s_mcp.pagefit import body_bottom_mm, content_bottom_mm, room_by_page

HP_URI = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HP = "{" + HP_URI + "}"
PT_PER_MM = 72 / 25.4


def expected_from_xml(hwpx) -> float:
    """첫 pagePr의 height − margin.bottom − margin.footer(HWPUNIT → mm)."""
    with zipfile.ZipFile(hwpx) as z:
        root = ET.fromstring(z.read("Contents/section0.xml"))
    page_pr = next(root.iter(HP + "pagePr"))
    margin = page_pr.find(HP + "margin")
    return (int(page_pr.get("height")) - int(margin.get("bottom")) - int(margin.get("footer"))) / 283.465


def page_setup_hwpx(path, *setups):
    """section0.xml에 쪽 설정만 든 작은 hwpx. setups: (height, bottom, footer)를 문서 순서대로."""
    body = "".join(
        f'<hp:pagePr landscape="WIDELY" width="59528" height="{h}">'
        f'<hp:margin header="4252" footer="{f}" gutter="0" left="8504" right="8504" top="5668" bottom="{b}"/>'
        "</hp:pagePr>"
        for h, b, f in setups)
    xml = (f'<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="{HP_URI}">'
           f"<hp:p><hp:run><hp:secPr>{body}</hp:secPr></hp:run></hp:p></hs:sec>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Contents/section0.xml", xml)
    return path


def _page_with_marks(doc, box_bottom_mm: float | None):
    """본문 글(100mm), 표 같은 상자(아래 끝 box_bottom_mm), 꼬리말 쪽 번호(285mm), 쪽 테두리를 넣은 쪽."""
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100 * PT_PER_MM), "본문 글입니다.", fontname="korea", fontsize=10)
    if box_bottom_mm is not None:
        page.draw_rect(pymupdf.Rect(72, 150 * PT_PER_MM, 300, box_bottom_mm * PT_PER_MM), width=0.5)
    page.insert_text((290, 285 * PT_PER_MM), "1", fontname="korea", fontsize=10)
    page.draw_rect(pymupdf.Rect(10, 10, 585, 832), width=0.5)
    return page


# ---- 계획서의 시험 ----

def test_body_bottom_from_page_setup(sample_hwpx):
    # create_document 기본 틀의 쪽 설정 값으로 계산한 값과 같아야 한다(시험 안에서 XML을 읽어 기대값 계산)
    assert body_bottom_mm(sample_hwpx) == pytest.approx(expected_from_xml(sample_hwpx), abs=0.1)


# ---- 더한 시험 ----

def test_body_bottom_reference_and_first_page_setup_only(tmp_path):
    # 실제 키트 문서에서 잰 값: 쪽 높이 84186, 아래 여백 4252, 꼬리말 2834 → 본문 아래 끝 약 271.97mm
    # (식으로는 77100 / 283.465 = 271.99mm. 두 번째 쪽 설정은 보지 않는다)
    hwpx = page_setup_hwpx(tmp_path / "a.hwpx", (84186, 4252, 2834), (59528, 0, 0))
    assert body_bottom_mm(hwpx) == pytest.approx(77100 / 283.465)
    assert body_bottom_mm(hwpx) == pytest.approx(271.97, abs=0.05)


def test_body_bottom_without_page_setup_is_value_error(tmp_path):
    hwpx = tmp_path / "b.hwpx"
    with zipfile.ZipFile(hwpx, "w") as z:
        z.writestr("Contents/section0.xml", f'<hs:sec xmlns:hs="x" xmlns:hp="{HP_URI}"><hp:p/></hs:sec>')
    with pytest.raises(ValueError):
        body_bottom_mm(hwpx)


def test_content_bottom_ignores_marks_below_limit():
    doc = pymupdf.open()
    page = _page_with_marks(doc, 180)
    # 쪽 번호(285mm)와 쪽 테두리(293mm)는 limit + 2 아래라 빠지고, 상자 아래 끝 180mm가 가장 아래다
    assert content_bottom_mm(page, 200) == pytest.approx(180, abs=0.3)
    # limit을 넓히면 쪽 번호까지 들어온다
    assert content_bottom_mm(page, 288) > 285


def _append_content(doc, page, stream: bytes) -> None:
    """쪽 내용 끝에 PDF 그리기 명령을 덧붙인다(잘라 내기 시험용)."""
    xref = doc.get_new_xref()
    doc.update_object(xref, "<<>>")
    doc.update_stream(xref, stream)
    refs = " ".join(f"{x} 0 R" for x in [*page.get_contents(), xref])
    doc.xref_set_key(page.xref, "Contents", f"[{refs}]")


def _pdf_y(mm: float, page_height_pt: float = 842) -> float:
    """위에서 잰 mm → PDF 좌표(아래에서 잰 pt)."""
    return page_height_pt - mm * PT_PER_MM


def test_content_bottom_counts_only_visible_part_of_clipped_drawings():
    # 실제 평가서(2026-11-28 받아들이기 시험): 한글은 제목 띠의 그러데이션을 큰 사각형 수십 개로 그리고
    # 띠 모양으로 잘라 낸다. 잘라 내기를 무시하면 쪽 아래(본문 아래 끝 근처)까지 내려간 것으로 잰다.
    doc = pymupdf.open()
    page = _page_with_marks(doc, 180)
    band_top, band_bottom, square_bottom = 25, 35, 270
    clip_y, clip_h = _pdf_y(band_bottom), (band_bottom - band_top) * PT_PER_MM
    fill_y, fill_h = _pdf_y(square_bottom), (square_bottom - 20) * PT_PER_MM
    line_y = _pdf_y(200)
    stream = (f"q 72 {clip_y:.2f} 300 {clip_h:.2f} re W n 0 0 1 rg -150 {fill_y:.2f} 700 {fill_h:.2f} re f Q\n"
              f"q 0 0 595 842 re W n 0.5 w 72 {line_y:.2f} m 300 {line_y:.2f} l S Q\n").encode()
    _append_content(doc, page, stream)
    # 잘린 사각형은 띠 아래 끝(35mm)까지만 보인다. 가장 아래는 쪽 전체로 잘라 낸 가로선(200mm)이다
    assert content_bottom_mm(page, 272) == pytest.approx(200, abs=0.5)


def test_room_by_page(tmp_path):
    pdf = tmp_path / "two.pdf"
    doc = pymupdf.open()
    _page_with_marks(doc, 180)
    _page_with_marks(doc, None)
    doc.save(pdf)
    doc.close()
    hwpx = page_setup_hwpx(tmp_path / "c.hwpx", (84186, 4252, 2834))
    rooms = room_by_page(pdf, hwpx)
    assert len(rooms) == 2
    assert rooms[0] == pytest.approx(77100 / 283.465 - 180, abs=0.3)
    assert 165 < rooms[1] < 172  # 본문 글 한 줄(100mm 기준선)만 남은 쪽
    assert all(r == round(r, 1) for r in rooms)
