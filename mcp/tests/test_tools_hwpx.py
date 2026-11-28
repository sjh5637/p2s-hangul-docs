import inspect
import json
from pathlib import Path

import pytest

from conftest import FIRST_WORD, tool_names
from p2s_mcp.server import build_server
from p2s_mcp.tools_hwpx import (ALLOWED, BLOCKED, GROUP, SCRIPT_OPTIONS, gonmun_lint, hwpx_analyze,
                                hwpx_build, hwpx_content_guard, hwpx_create, hwpx_edit, hwpx_finalize,
                                hwpx_fix_namespaces, hwpx_pack, hwpx_page_guard, hwpx_slots, hwpx_text,
                                hwpx_unpack, hwpx_validate)

FINALIZE = "hwpx/scripts/finalize_hwpx.py"
NAMES = {"hwpx_analyze", "hwpx_slots", "hwpx_edit", "hwpx_create", "hwpx_build", "hwpx_validate",
         "hwpx_text", "hwpx_page_guard", "hwpx_content_guard", "hwpx_finalize", "hwpx_fix_namespaces",
         "gonmun_lint", "hwpx_pack", "hwpx_unpack"}


def _runtime_dir(kit_tmp, name: str) -> Path:
    return kit_tmp.runtime / "hwpx_tools" / name


# ---- 옵션 허용 목록 ----

def test_group_and_registered():
    assert GROUP == "extra"
    assert NAMES <= tool_names(build_server())


def test_allowed_excludes_blocked():
    assert BLOCKED == {FINALIZE: {"--hancom", "--visible"}}
    assert not (ALLOWED[FINALIZE] & BLOCKED[FINALIZE])
    assert {"--output", "-o", "--strip-linesegarray", "--layout", "--json"} <= ALLOWED[FINALIZE]
    for rel, options in SCRIPT_OPTIONS.items():
        assert options == ALLOWED[rel]


def test_hancom_blocked(sample_hwpx):
    r = hwpx_finalize(str(sample_hwpx), extra_args=["--hancom"])
    assert not r["ok"] and "넘길 수 없어요" in r["summary"]


@pytest.mark.parametrize("extra", [["--visible"], ["--hancom=1"], ["--han"], ["--nope"], ["x.hwpx"], ["--"]])
def test_other_extras_refused(sample_hwpx, extra):
    r = hwpx_finalize(str(sample_hwpx), extra_args=extra)
    assert not r["ok"] and "넘길 수 없어요" in r["summary"]


def test_allowed_extra_option_passes(sample_hwpx):
    assert hwpx_finalize(str(sample_hwpx), extra_args=["--layout"])["ok"]


def test_fix_namespaces_requires_output(sample_hwpx):
    with pytest.raises(TypeError):
        hwpx_fix_namespaces(str(sample_hwpx))


def test_extra_write_option_checked(sample_hwpx, kit_tmp):
    bad = kit_tmp.job / "원본" / "s.json"
    for form in (["--output", str(bad)], [f"--output={bad}"], ["-o", str(bad)]):
        r = hwpx_slots(str(sample_hwpx), extra_args=form)
        assert not r["ok"] and "원본" in r["summary"]
    assert not bad.exists()


def test_extra_write_option_duplicate_refused(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "s.json"
    r = hwpx_slots(str(sample_hwpx), output=str(out), extra_args=["--output", str(out) + "2"])
    assert not r["ok"]


def test_page_guard_write_budget_checked(sample_hwpx, kit_tmp):
    r = hwpx_page_guard(str(sample_hwpx), write_budget=str(kit_tmp.job / "원본" / "b.json"))
    assert not r["ok"] and "원본" in r["summary"]


def test_page_guard_writes_budget_and_checks(sample_hwpx, kit_tmp):
    budget = kit_tmp.job / "결과" / "b.json"
    r = hwpx_page_guard(str(sample_hwpx), write_budget=str(budget))
    assert r["ok"] and budget.is_file()
    r = hwpx_page_guard(str(sample_hwpx), output=str(sample_hwpx), budget_profile=str(budget), json_out=True)
    assert r["ok"]


def test_page_guard_says_it_estimates_not_counts_pages(sample_hwpx, kit_tmp):
    """page_guard.py는 쪽수를 세지 못한다(쪽이 밀릴 위험만 어림한다). 설명과 결과가 쪽수를 확인했다고 하지 않는다."""
    desc = inspect.cleandoc(hwpx_page_guard.__doc__)
    assert "위험" in desc and "hangul_verify" in desc and "쪽수·구조" not in desc
    r = hwpx_page_guard(str(sample_hwpx), output=str(sample_hwpx))
    assert r["ok"] and "위험" in r["summary"] and "hangul_verify" in r["summary"]


def test_finalize_strip_needs_output(sample_hwpx, kit_tmp):
    before = sample_hwpx.read_bytes()
    r = hwpx_finalize(str(sample_hwpx), strip_linesegarray=True)
    assert not r["ok"]
    r = hwpx_finalize(str(sample_hwpx), extra_args=["--strip-linesegarray"])
    assert not r["ok"]
    assert sample_hwpx.read_bytes() == before


def test_finalize_output_needs_strip(sample_hwpx, kit_tmp):
    """줄 배치 기록을 지우지 않으면 스크립트는 새 파일을 만들지 않는다. output만 주면 거짓 실패 대신 미리 알린다."""
    out = kit_tmp.job / "결과" / "f.hwpx"
    for kwargs in ({"output": str(out)}, {"extra_args": ["--output", str(out)]}, {"extra_args": [f"-o={out}"]},
                   {"output": str(out), "layout": True}):
        r = hwpx_finalize(str(sample_hwpx), **kwargs)
        assert r["ok"] is False and "strip_linesegarray" in r["summary"] and "함께" in r["summary"], kwargs
    assert not out.exists()


def test_finalize_strip_with_output(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "f.hwpx"
    rep = kit_tmp.job / "결과" / "f.json"
    r = hwpx_finalize(str(sample_hwpx), output=str(out), strip_linesegarray=True, json_path=str(rep))
    assert r["ok"] and out.is_file()
    assert json.loads(rep.read_text(encoding="utf-8"))["status"] in {"PASS", "WARN"}


def test_finalize_json_path_checked(sample_hwpx, kit_tmp):
    r = hwpx_finalize(str(sample_hwpx), json_path=str(kit_tmp.job / "원본" / "r.json"))
    assert not r["ok"] and "원본" in r["summary"]


# ---- 읽기·쓰기 도구 ----

def test_validate_ok(sample_hwpx):
    assert hwpx_validate(str(sample_hwpx))["ok"]
    assert hwpx_validate(str(sample_hwpx), layout=True)["ok"]


def test_missing_input_is_polite(kit_tmp):
    r = hwpx_validate(str(kit_tmp.job / "결과" / "없음.hwpx"))
    assert not r["ok"] and "파일이 없어요" in r["summary"]


def test_edit_replace_roundtrip(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "e.hwpx"
    assert hwpx_edit(str(sample_hwpx), str(out), replace=[f"{FIRST_WORD}=바뀐말"])["ok"]
    assert "바뀐말" in hwpx_text(str(out))["stdout"]


def test_edit_refuses_original_and_existing(sample_hwpx, kit_tmp):
    r = hwpx_edit(str(sample_hwpx), str(kit_tmp.job / "원본" / "e.hwpx"), replace=["a=b"])
    assert not r["ok"] and "원본" in r["summary"]
    r = hwpx_edit(str(sample_hwpx), str(sample_hwpx), replace=["a=b"])
    assert not r["ok"] and "덮어쓰지" in r["summary"]


def test_text_to_file(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "t.txt"
    r = hwpx_text(str(sample_hwpx), format="markdown", include_tables=True, output=str(out))
    assert r["ok"] and FIRST_WORD in out.read_text(encoding="utf-8")


def test_slots_and_analyze(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "s.json"
    assert hwpx_slots(str(sample_hwpx), output=str(out), no_empty_cells=True)["ok"] and out.is_file()
    assert hwpx_slots(str(sample_hwpx), pretty=True, preview_len=20)["ok"]
    header = kit_tmp.job / "결과" / "h.xml"
    r = hwpx_analyze(str(sample_hwpx), extract_header=str(header))
    assert r["ok"] and header.is_file()
    r = hwpx_analyze(str(sample_hwpx), extract_section=str(kit_tmp.job / "원본" / "s.xml"))
    assert not r["ok"] and "원본" in r["summary"]


def test_build_and_create(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "b.hwpx"
    r = hwpx_build(str(out), template="minutes", title="시험")
    assert r["ok"] and out.is_file()
    md = kit_tmp.job / "참고" / "in.md"
    md.write_text("# 제목\n\n본문 문단입니다.\n", encoding="utf-8")
    made = kit_tmp.job / "결과" / "c.hwpx"
    r = hwpx_create(str(md), str(made))
    assert r["ok"], r
    assert "본문 문단입니다" in hwpx_text(str(made))["stdout"]


def test_content_guard(sample_hwpx):
    assert hwpx_content_guard(str(sample_hwpx), require=[FIRST_WORD], json_out=True)["ok"]
    r = hwpx_content_guard(str(sample_hwpx), forbid=[FIRST_WORD])
    assert not r["ok"]


def test_gonmun_lint(kit_tmp, sample_hwpx):
    txt = kit_tmp.job / "참고" / "g.txt"
    txt.write_text("1. 시험 문장입니다.\n", encoding="utf-8")
    assert gonmun_lint(file=str(txt), format="text")["ok"]
    assert gonmun_lint(hwpx=str(sample_hwpx))["ok"]
    assert not gonmun_lint()["ok"]


def test_fix_namespaces(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "n.hwpx"
    assert hwpx_fix_namespaces(str(sample_hwpx), str(out))["ok"] and out.is_file()


# ---- 풀기·묶기 ----

def test_unpack_only_in_runtime(sample_hwpx, tmp_path):
    assert not hwpx_unpack(str(sample_hwpx), str(tmp_path / "x"))["ok"]
    assert not (tmp_path / "x").exists()


def test_unpack_not_temp(sample_hwpx, kit_tmp):
    r = hwpx_unpack(str(sample_hwpx), str(kit_tmp.temp / "x"))
    assert not r["ok"] and not (kit_tmp.temp / "x").exists()


def test_unpack_existing_dir_refused(sample_hwpx, kit_tmp):
    target = _runtime_dir(kit_tmp, "있음")
    target.mkdir(parents=True)
    r = hwpx_unpack(str(sample_hwpx), str(target))
    assert not r["ok"] and "이미" in r["summary"]
    assert not hwpx_unpack(str(sample_hwpx), str(kit_tmp.runtime))["ok"]


def test_unpack_pack_roundtrip(sample_hwpx, kit_tmp):
    target = _runtime_dir(kit_tmp, "풀기")
    r = hwpx_unpack(str(sample_hwpx), str(target), pretty=False)
    assert r["ok"] and (target / "mimetype").is_file()
    out = kit_tmp.job / "결과" / "p.hwpx"
    assert hwpx_pack(str(target), str(out))["ok"] and out.is_file()
    assert FIRST_WORD in hwpx_text(str(out))["stdout"]
    r = hwpx_pack(str(target), str(kit_tmp.job / "원본" / "p.hwpx"))
    assert not r["ok"] and "원본" in r["summary"]
    assert not hwpx_pack(str(kit_tmp.job / "없는폴더"), str(kit_tmp.job / "결과" / "q.hwpx"))["ok"]



def test_create_without_python_hwpx_is_polite(sample_hwpx, kit_tmp, monkeypatch):
    from p2s_mcp import tools_hwpx
    from p2s_mcp.runner import RunResult

    def fake(rel, args, **kwargs):
        return RunResult(ok=False, code=1, stdout="", seconds=0.1, timed_out=False, violations=[],
                         stderr="Traceback\nModuleNotFoundError: No module named 'hwpx'\n")

    monkeypatch.setattr(tools_hwpx, "run_kit", fake)
    md = kit_tmp.job / "참고" / "in.md"
    md.write_text("본문\n", encoding="utf-8")
    r = hwpx_create(str(md), str(kit_tmp.job / "결과" / "c.hwpx"))
    assert not r["ok"] and "setup.ps1을 다시 실행해 주세요" in r["summary"]
