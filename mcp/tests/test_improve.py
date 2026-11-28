"""보완 기록(note_improvement)과 점검(review_improvements) 시험."""

import json

from conftest import tool_names
from p2s_mcp import paths
from p2s_mcp.improve import note_improvement, review_improvements
from p2s_mcp.server import build_server
from p2s_mcp.usage_log import log_call


def _rows(path):
    return [l for l in path.read_text(encoding="utf-8").splitlines() if l.startswith("| 20")]


def test_note_appends_row_and_shortens_job(tmp_kit_docs):
    r = note_improvement("hangul_verify", "작업/04_예시 평가 2학기 정리 파일에서 시간 초과", "직접 hwp.py 실행")
    row = tmp_kit_docs.read_text(encoding="utf-8").splitlines()[-1]
    assert "작업/04" in row and "예시 평가" not in row and r["pending"] == 1
    assert "이름" in r["summary"]  # 학교·사람 이름 확인 안내


def test_note_shortens_backslash_job_and_escapes(tmp_kit_docs):
    note_improvement("t", "작업\\05_가나다\\결과 | 표가\n깨짐", "풂", script=".runtime/x.py")
    row = _rows(tmp_kit_docs)[-1]
    assert "작업/05" in row and "가나다" not in row
    assert row.count("|") == 7 and "\n" not in row and "／" in row
    assert row.endswith("|  |")


def test_note_creates_document_with_header(kit_tmp):
    path = kit_tmp.docs / "MCP_보완목록.md"
    assert not path.exists()
    note_improvement("t", "문제", "풂")
    text = path.read_text(encoding="utf-8")
    assert "두 작업 이상" in text and "다섯 개" in text and "5개 이상" in text
    assert "| 날짜 | 도구 | 무엇이 안 됐나 | 어떻게 풀었나 | 쓴 스크립트 위치 | 처리 |" in text
    assert len(_rows(path)) == 1


def test_pending_ignores_handled_rows(tmp_kit_docs):
    note_improvement("t", "a", "b")
    with open(tmp_kit_docs, "a", encoding="utf-8") as f:
        f.write("| 2026-11-01 | t | 옛 일 | 풂 | - | 처리: 2026-11-02, 0.1.0 |\n")
    assert review_improvements()["pending"] == 1


def test_review_due_after_five(tmp_kit_docs):
    for i in range(4):
        note_improvement("t", f"문제{i}", "풂")
    assert review_improvements()["due"] is False
    note_improvement("t", "문제4", "풂")
    r = review_improvements()
    assert r["due"] is True and r["pending"] == 5
    assert any("보완" in s for s in r["suggestions"])


def test_review_lists_unused_tools(kit_tmp):
    build_server()
    log_call("hwpx_doctor", True, 0.1, None, None)
    unused = review_improvements()["unused"]
    assert "hwpx_edit" in unused and "hwpx_doctor" not in unused


def test_review_unused_follows_registered_tools(kit_tmp):
    server = build_server(env={"P2S_MCP_TOOLS": "core"})
    assert "hwpx_edit" not in tool_names(server)
    assert "hwpx_edit" not in review_improvements()["unused"]


def test_review_stats_and_skips_corrupt_lines(kit_tmp):
    build_server()
    for ok in (False, False, False, True, True):
        log_call("hangul_verify", ok, 2.0, None if ok else "boom", "03_작업")
    log_call("slow_tool", True, 90.0, None, "04_x")
    with open(paths.mcp_dir() / "usage.jsonl", "a", encoding="utf-8") as f:
        f.write("깨진 줄\n" + json.dumps({"tool": "no_ts"}) + "\n[1]\n")
    r = review_improvements()
    assert r["calls"]["hangul_verify"] == {"count": 5, "fail_rate": 0.6, "avg_sec": 2.0}
    assert r["failing"] == ["hangul_verify"] and r["slow"] == ["slow_tool"]
    assert r["jobs_seen"] == 2
    assert any("hangul_verify가 자주 실패해요(5번 중 3번)" in s for s in r["suggestions"])


def test_review_without_any_log(kit_tmp):
    r = review_improvements()
    assert r["calls"] == {} and r["pending"] == 0 and r["due"] is False and r["jobs_seen"] == 0


# ---- 검토 보완 1: 작업 폴더 이름과 경로 줄이기 ----

def _last_cells(path):
    return [c.strip() for c in _rows(path)[-1].strip("|").split("|")]


def test_job_name_on_disk_keeps_rest_of_text(tmp_kit_docs, kit_tmp):
    (kit_tmp.jobs / "04_예시 평가 2학기 정리").mkdir()
    note_improvement("t", "작업/04_예시 평가 2학기 정리 파일에서 시간 초과", "04_예시 평가 2학기 정리 폴더에서 직접 실행")
    cells = _last_cells(tmp_kit_docs)
    assert cells[2] == "작업/04 파일에서 시간 초과"
    assert cells[3] == "04 폴더에서 직접 실행"
    assert "예시 평가" not in "".join(cells) and "만들기" not in "".join(cells)


def test_job_name_not_on_disk_uses_fallback(tmp_kit_docs):
    note_improvement("t", "작업\\07_없는이름 에서 실패", "풂")
    assert _last_cells(tmp_kit_docs)[2] == "작업/07 에서 실패"


def test_absolute_paths_are_shortened_in_every_cell(tmp_kit_docs):
    drive = r"Z:\내 드라이브\01. 업무\x.hwpx"
    note_improvement(drive, "C:/Users/someone/a.py 에서 막힘", r"D:\자료 폴더\b.py 로 풂", script=r"C:\Users\someone\c.py")
    cells = _last_cells(tmp_kit_docs)
    assert cells[1] == r"<경로>\x.hwpx"
    assert cells[2] == r"<경로>\a.py 에서 막힘"
    assert cells[3] == r"<경로>\b.py 로 풂"
    assert cells[4] == r"<경로>\c.py"
    text = "".join(cells)
    assert "someone" not in text and "내 드라이브" not in text and "자료 폴더" not in text


def test_kit_relative_path_is_kept(tmp_kit_docs):
    note_improvement(".runtime/mcp/spike/a.py", ".runtime/mcp/spike/a.py 를 고침", "풂", script=".runtime/mcp/spike/a.py")
    cells = _last_cells(tmp_kit_docs)
    assert cells[1] == cells[4] == ".runtime/mcp/spike/a.py" and cells[2] == ".runtime/mcp/spike/a.py 를 고침"
