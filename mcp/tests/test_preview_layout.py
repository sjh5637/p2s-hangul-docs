import os
import subprocess
import sys
import threading
from pathlib import Path

import pymupdf

import p2s_mcp
from p2s_mcp.preview_layout import assign_doc_numbers, hwpx_table_heads, page_layout


def _page_with(draw) -> pymupdf.Page:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    draw(page)
    return page


def _text(page, x, y, s):
    page.insert_text((x, y), s, fontname="korea", fontsize=11)


def test_single_cell_box_is_found():
    """한글의 1칸 표(자유 기재 상자)는 PyMuPDF가 표로 치지 않는다. 선으로 상자를 찾아 칸 하나로 낸다."""
    def draw(page):
        page.draw_rect(pymupdf.Rect(58, 300, 537, 700), color=(0, 0, 0), width=1.08)
        _text(page, 80, 330, "○ 지원 동기")
    lay = page_layout(_page_with(draw))
    assert len(lay["tables"]) == 1 and len(lay["cells"]) == 1
    t, c = lay["tables"][0], lay["cells"][0]
    assert t["rows"] == [t["b"]] and len(t["cols"]) == 1 and "지원 동기" in t["head"]
    assert c["r"] == 1 and c["c"] == 1 and "지원 동기" in c["x"] and c["b"] == t["b"]


def test_box_split_across_pages_has_no_text_rule():
    """쪽을 넘어 나뉜 상자의 둘째 쪽 조각처럼 네 변이 다 있으면 잡는다. 짧은 선·글자 모양 선은 상자가 아니다."""
    def draw(page):
        page.draw_rect(pymupdf.Rect(58, 58, 537, 649), color=(0, 0, 0), width=1.08)
        page.draw_line((300, 750), (310, 750), color=(0, 0, 0), width=0.4)  # 짧은 선
        _text(page, 80, 90, "- 교원 연수와 캠프 강의")
    lay = page_layout(_page_with(draw))
    assert len(lay["tables"]) == 1 and lay["tables"][0]["b"] == [round(58 / 595, 5), round(58 / 842, 5),
                                                                  round(537 / 595, 5), round(649 / 842, 5)]


def test_two_row_table_with_merged_row_is_found():
    """윗줄 두 칸, 아랫줄 한 칸(병합)인 '추천의견' 표. 레이아웃 분석기가 표가 아니라고 해도 선으로 찾는다."""
    def draw(page):
        for y in (58, 343, 715):
            page.draw_line((58, y), (537, y), color=(0, 0, 0), width=1.08)
        page.draw_line((58, 58), (58, 715), color=(0, 0, 0), width=1.08)
        page.draw_line((537, 58), (537, 715), color=(0, 0, 0), width=1.08)
        page.draw_line((120, 58), (120, 343), color=(0, 0, 0), width=1.08)
        _text(page, 65, 200, "추천의견")
        _text(page, 80, 380, "위의 기록은 사실과 틀림없으며")
    lay = page_layout(_page_with(draw))
    assert len(lay["tables"]) == 1
    texts = [c["x"] for c in lay["cells"]]
    assert any("추천의견" in x for x in texts) and any("사실과" in x for x in texts)


def test_dotted_box_is_found():
    """점선 테두리(작은 점을 이어 그린 선)도 선으로 이어 붙여 상자로 찾는다."""
    def draw(page):
        x0, y0, x1, y1 = 60, 160, 535, 440
        for x in range(x0, x1 + 1, 3):
            for y in (y0, y1):
                page.draw_circle((x, y), 0.4, color=(0, 0, 0), fill=(0, 0, 0), width=0.12)
        for y in range(y0, y1 + 1, 3):
            for x in (x0, x1):
                page.draw_circle((x, y), 0.4, color=(0, 0, 0), fill=(0, 0, 0), width=0.12)
        _text(page, 80, 200, "개인정보보호법 제15조에 따라")
    lay = page_layout(_page_with(draw))
    assert len(lay["tables"]) == 1 and "개인정보보호법" in lay["cells"][0]["x"]


def test_box_around_small_table_is_kept_underneath():
    """점선 상자 안에 작은 표가 있는 동의서 모양. 바깥 상자도 잡고, 작은 표 칸이 화면에서 위에 오도록
    상자 칸을 목록 앞에 둔다(먼저 그린 것이 밑에 깔린다)."""
    def draw(page):
        page.draw_rect(pymupdf.Rect(60, 160, 535, 440), color=(0, 0, 0), width=0.5)
        for x in (200, 300, 400):
            page.draw_line((x, 150), (x, 180), color=(0, 0, 0), width=0.5)
        page.draw_line((200, 150), (400, 150), color=(0, 0, 0), width=0.5)
        page.draw_line((200, 180), (400, 180), color=(0, 0, 0), width=0.5)
        _text(page, 210, 170, "동의 칸")
        _text(page, 310, 170, "제공 칸")
        _text(page, 80, 300, "개인정보보호법 제15조에 따라")
    lay = page_layout(_page_with(draw))
    assert len(lay["tables"]) == 2
    first = lay["cells"][0]
    assert "개인정보보호법" in first["x"] and first["b"][2] - first["b"][0] > 0.7
    assert any(c["x"] == "동의 칸" for c in lay["cells"][1:])


def test_box_with_title_cell_on_its_top_edge():
    """실제 동의서: 제목 칸이 상자 윗변에 걸쳐 앉아 윗변이 둘로 끊겼다. 틈을 제목 칸(찾은 표)이 메우면 상자다.
    틈이 비어 있는 나란한 두 상자는 하나로 합치지 않는다."""
    def draw(page):
        k = dict(color=(0, 0, 0), width=0.5)
        page.draw_line((60, 167), (200, 167), **k)
        page.draw_line((397, 167), (535, 167), **k)
        page.draw_line((60, 458), (535, 458), **k)
        page.draw_line((60, 167), (60, 458), **k)
        page.draw_line((535, 167), (535, 458), **k)
        for x in (200, 300, 397):  # 윗변에 걸친 제목 칸(2칸 표)
            page.draw_line((x, 156), (x, 179), **k)
        page.draw_line((200, 156), (397, 156), **k)
        page.draw_line((200, 179), (397, 179), **k)
        _text(page, 210, 172, "제목 칸")
        _text(page, 80, 300, "개인정보보호법 제15조에 따라")
        for x0 in (60, 320):  # 아래쪽: 틈을 두고 나란한 상자 둘
            page.draw_rect(pymupdf.Rect(x0, 600, x0 + 200, 700), **k)
            _text(page, x0 + 20, 650, "나란한 상자")
    lay = page_layout(_page_with(draw))
    boxes = [t for t in lay["tables"] if len(t["rows"]) == 1 and len(t["cols"]) == 1]
    assert any("개인정보보호법" in t["head"] for t in boxes)
    side = [t for t in boxes if "나란한" in t["head"]]
    assert len(side) == 2 and all(t["b"][2] - t["b"][0] < 0.4 for t in side)


STDIN_WAIT_CHILD = """
import os, sys, threading
import pymupdf
from p2s_mcp import preview_layout
preview_layout.warm_up()            # 서버 main()처럼 입력을 읽기 전에 미리 불러 둔다
threading.Thread(target=sys.stdin.buffer.readline, daemon=True).start()  # MCP 서버처럼 입력을 기다리는 스레드
lay = preview_layout.page_layout(pymupdf.open(sys.argv[1])[1])
print("done", len(lay["tables"]), flush=True)
os._exit(0)  # 입력을 기다리는 스레드가 있어 정상 종료하면 파이썬이 멈출 수 있다
"""


def test_first_table_search_does_not_hang_while_stdin_is_waiting(sample_pdf):
    """Windows에서 다른 스레드가 표준 입력(파이프)을 기다리는 중에 numpy 같은 C 확장을 처음 불러오면
    입력이 한 줄 올 때까지 멈춘다(2026-11-29 실측: 서버를 켠 뒤 첫 미리보기가 2~6분 멈춤).
    warm_up()을 먼저 부르면 입력을 보내지 않아도 표 찾기가 끝난다."""
    pkg_root = str(Path(p2s_mcp.__file__).resolve().parents[1])
    env = {**os.environ, "PYTHONPATH": pkg_root + os.pathsep + os.environ.get("PYTHONPATH", "")}
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-c", STDIN_WAIT_CHILD, str(sample_pdf)],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    out = []
    reader = threading.Thread(target=lambda: out.append(p.stdout.readline().decode("utf-8", "replace")), daemon=True)
    reader.start()
    reader.join(timeout=60)  # 입력은 보내지 않는다(보내면 멈춤이 풀려 시험이 되지 않는다)
    try:
        assert out and out[0].startswith("done 1"), "입력을 기다리는 동안 표 찾기가 멈췄어요"
    finally:
        p.stdin.close()
        p.kill()
        p.wait(timeout=10)


def test_server_main_warms_up_before_serving(monkeypatch):
    """main()은 서버가 입력을 읽기(run) 전에 warm_up을 부른다."""
    import p2s_mcp.__main__ as entry
    calls = []

    class FakeServer:
        def run(self):
            calls.append("run")

    monkeypatch.setattr(entry, "build_server", lambda: FakeServer())
    monkeypatch.setattr(entry, "warm_up", lambda: calls.append("warm_up"))
    entry.main()
    assert calls == ["warm_up", "run"]


def test_layout_finds_table_and_cells(sample_pdf):
    lay = page_layout(pymupdf.open(sample_pdf)[1])
    assert len(lay["tables"]) == 1 and len(lay["cells"]) == 9
    assert all(0 <= v <= 1 for c in lay["cells"] for v in c["b"])
    t = lay["tables"][0]
    assert t["col_names"] == ["칸11", "칸12", "칸13"] and t["head"] == "칸11 | 칸12 | 칸13"
    assert len(t["rows"]) == 3 and len(t["cols"]) == 3 and t["doc"] is None


def test_words_sorted_top_to_bottom(sample_pdf):
    ws = page_layout(pymupdf.open(sample_pdf)[0])["words"]
    assert ws
    assert [w["b"][1] for w in ws] == sorted(w["b"][1] for w in ws)


def test_words_sorted_left_to_right_within_line(sample_pdf):
    ws = page_layout(pymupdf.open(sample_pdf)[1])["words"]
    row = [w for w in ws if w["x"] in ("칸11", "칸12", "칸13")]
    assert [w["x"] for w in row] == ["칸11", "칸12", "칸13"]


def test_doc_numbers_with_repeated_header():
    pages = [{"tables": [{"head": "가나"}, {"head": "순내용"}]}, {"tables": [{"head": "순내용"}, {"head": "다라"}]}]
    assign_doc_numbers(pages, ["가나", "순내용", "다라"])
    assert [t["doc"] for p in pages for t in p["tables"]] == [1, 2, 2, 3]


def test_doc_numbers_unmatched_is_none_and_does_not_advance():
    pages = [{"tables": [{"head": "없는표"}, {"head": "가 | 나"}]}]
    assign_doc_numbers(pages, ["가나"])
    assert [t["doc"] for t in pages[0]["tables"]] == [None, 1]


def test_hwpx_table_heads(sample_hwpx):
    assert hwpx_table_heads(sample_hwpx) == ["칸11칸12칸13"]
