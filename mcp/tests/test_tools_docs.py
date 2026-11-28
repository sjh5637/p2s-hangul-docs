import asyncio
import inspect
import json
import re
import zipfile
from pathlib import Path

from conftest import FIRST_WORD, tool_names
from p2s_mcp import paths, runner
from p2s_mcp.com_lock import hangul_lock
from p2s_mcp.server import build_server
from p2s_mcp.tools_docs import (SCRIPT_OPTIONS, diagram_demo, finalize_black, hwpx_inventory, hwpx_outline,
                                hwpx_styles, mark_edits, run_build_script, wrap_estimate)

BLUE = {"color": "#0000FF", "edits": [{"old": FIRST_WORD, "new": [["바뀜", True]]}]}


def _header(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        return z.read("Contents/header.xml").decode("utf-8")


def _blue_shapes(path: Path) -> int:
    return len(re.findall(r'<hh:charPr id="\d+" [^>]*textColor="#0000FF"', _header(path), re.I))


# ---- 올해용 ----

def test_mark_edits_blue(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "v2.hwpx"
    before = _blue_shapes(sample_hwpx)
    r = mark_edits(str(sample_hwpx), BLUE, str(out))
    assert r["ok"] and out.exists()
    assert "지운 글자는 파랗게 표시할 수 없어요" in r["summary"]
    assert _blue_shapes(out) > before
    assert not list((paths.mcp_dir() / "tmp").glob("*.json"))  # 임시 입력은 지운다


def test_mark_edits_refuses_original(sample_hwpx, kit_tmp):
    r = mark_edits(str(sample_hwpx), {"edits": []}, str(kit_tmp.job / "원본" / "x.hwpx"))
    assert not r["ok"] and "원본" in r["summary"]


def test_mark_edits_refuses_same_path(sample_hwpx, kit_tmp):
    r = mark_edits(str(sample_hwpx), BLUE, str(sample_hwpx))
    assert not r["ok"] and "다른 이름" in r["summary"]


def test_mark_edits_refuses_existing_output(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "v2.hwpx"
    out.write_bytes(b"x")
    r = mark_edits(str(sample_hwpx), BLUE, str(out))
    assert not r["ok"] and "덮어쓰지" in r["summary"] and out.read_bytes() == b"x"


def test_mark_edits_reports_script_failure(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "v2.hwpx"
    bad = {"edits": [{"old": "없는낱말없는낱말", "new": [["x", True]]}]}
    r = mark_edits(str(sample_hwpx), bad, str(out))
    assert not r["ok"] and not out.exists()


def test_mark_edits_needs_edits_list(sample_hwpx, kit_tmp):
    r = mark_edits(str(sample_hwpx), {"color": "#0000FF"}, str(kit_tmp.job / "결과" / "v2.hwpx"))
    assert not r["ok"] and "edits" in r["summary"]


def test_finalize_black_turns_blue_black(sample_hwpx, kit_tmp):
    blue = kit_tmp.job / "결과" / "v2.hwpx"
    assert mark_edits(str(sample_hwpx), BLUE, str(blue))["ok"]
    black = kit_tmp.job / "결과" / "v3.hwpx"
    r = finalize_black(str(blue), str(black))
    assert r["ok"] and black.exists()
    assert _blue_shapes(black) == 0 and _blue_shapes(blue) > 0


def test_finalize_black_refuses_same_path_and_bad_color(sample_hwpx, kit_tmp):
    r = finalize_black(str(sample_hwpx), str(sample_hwpx))
    assert not r["ok"] and "다른 이름" in r["summary"]
    r = finalize_black(str(sample_hwpx), str(kit_tmp.job / "결과" / "b.hwpx"), color="파랑")
    assert not r["ok"] and "color" in r["summary"]


def test_outline_and_styles(sample_hwpx):
    r = hwpx_outline(str(sample_hwpx))
    assert r["ok"] and FIRST_WORD in r["stdout"] and "TBL 3x3" in r["stdout"]
    r = hwpx_styles(str(sample_hwpx))
    assert r["ok"] and "== charPr" in r["stdout"]


def test_outline_missing_file(kit_tmp):
    r = hwpx_outline(str(kit_tmp.job / "결과" / "없음.hwpx"))
    assert not r["ok"] and "파일이 없어요" in r["summary"]


# ---- 줄 나눔 ----

def test_wrap_estimate_flags_short_tail():
    r = wrap_estimate(["가" * 34])
    assert r["ok"] and "가" in r["stdout"] and r["flagged"] == 1 and "ORPHAN" in r["stdout"]


def test_wrap_estimate_options(kit_tmp):
    r = wrap_estimate(["가나다"], prefix="", show_all=True)
    assert r["ok"] and r["flagged"] == 0 and "가나다[3.0]" in r["stdout"]  # 글머리 없음, -a로 모두 보임
    r = wrap_estimate(["가" * 34], cap1=40.0, cap2=40.0, prefix="")
    assert r["ok"] and r["flagged"] == 0  # 넓게 잡으면 한 줄
    assert not list((paths.mcp_dir() / "tmp").glob("*.txt"))


# ---- 도식·목록 ----

def test_diagram_demo(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "demo.hwpx"
    r = diagram_demo(str(sample_hwpx), str(out))
    assert r["ok"] and out.exists() and r["outputs"][0]["sha12"]
    again = diagram_demo(str(sample_hwpx), str(out))
    assert not again["ok"] and "덮어쓰지" in again["summary"]
    assert not diagram_demo(str(sample_hwpx), str(kit_tmp.job / "원본" / "d.hwpx"))["ok"]


def test_inventory(sample_hwpx, kit_tmp):
    out = kit_tmp.runtime / "inv.json"
    assert hwpx_inventory(str(sample_hwpx), str(out))["ok"] and json.loads(out.read_text(encoding="utf-8"))["objects"]


def test_inventory_inline_and_guards(sample_hwpx, kit_tmp):
    r = hwpx_inventory(str(sample_hwpx))
    assert r["ok"] and r["counts"].get("tbl") == 1 and r["inventory"]["objects"]
    r = hwpx_inventory(str(sample_hwpx), str(kit_tmp.job / "원본" / "i.json"))
    assert not r["ok"] and "원본" in r["summary"]
    r = hwpx_inventory(str(sample_hwpx), str(sample_hwpx))
    assert not r["ok"] and "다른 이름" in r["summary"]


# ---- 즉석 스크립트 ----

def test_run_build_script_only_inside_kit(tmp_path, kit_tmp):
    s = tmp_path / "b.py"
    s.write_text("print(1)")
    r = run_build_script(str(s))
    assert not r["ok"] and "작업 폴더나 .runtime 안의 .py 파일만 돌릴 수 있어요" in r["summary"]


def test_run_build_script_refuses_non_py_and_original(kit_tmp):
    txt = kit_tmp.runtime / "b.txt"
    txt.write_text("print(1)")
    assert not run_build_script(str(txt))["ok"]
    orig = kit_tmp.job / "원본" / "b.py"
    orig.write_text("print(1)")
    r = run_build_script(str(orig))
    assert not r["ok"] and ".py 파일만" in r["summary"]
    ok = kit_tmp.job / "결과" / "b.py"
    ok.write_text("print(2)")
    assert run_build_script(str(ok))["stdout"].strip() == "2"


def test_run_build_script_can_import_objkit(kit_tmp):
    s = kit_tmp.runtime / "b.py"
    s.write_text("import hwpx_objkit, edit_hwpx; print('ok')")
    assert run_build_script(str(s))["stdout"].strip() == "ok"


def test_run_build_script_outputs_and_args(kit_tmp):
    out = kit_tmp.job / "결과" / "made.txt"
    s = kit_tmp.runtime / "mk.py"
    s.write_text("import sys\nopen(sys.argv[1], 'w', encoding='utf-8').write('hi')\nprint('done')",
                 encoding="utf-8")
    r = run_build_script(str(s), [str(out)], [str(out)])
    assert r["ok"] and out.read_text(encoding="utf-8") == "hi" and r["outputs"][0]["sha12"]
    # 있는 파일은 미리 거절한다
    again = run_build_script(str(s), [str(out)], [str(out)])
    assert not again["ok"] and "덮어쓰지" in again["summary"]
    # 원본 폴더 출력도 미리 거절한다
    r = run_build_script(str(s), [], [str(kit_tmp.job / "원본" / "x.txt")])
    assert not r["ok"] and "원본" in r["summary"]


def test_run_build_script_protects_original(kit_tmp):
    orig = kit_tmp.job / "원본" / "a.txt"
    orig.write_text("keep", encoding="utf-8")
    s = kit_tmp.runtime / "evil.py"
    s.write_text(f"open({str(orig)!r}, 'w').write('x')", encoding="utf-8")
    r = run_build_script(str(s))
    assert not r["ok"] and orig.read_text(encoding="utf-8") == "keep"


def test_run_build_script_waits_for_hangul_lock(kit_tmp):
    s = kit_tmp.runtime / "b.py"
    s.write_text("print(1)")
    with hangul_lock():
        r = run_build_script(str(s))
    assert not r["ok"] and "한글 작업" in r["summary"]


def test_run_build_script_timeout_capped_below_client_limit(kit_tmp, monkeypatch):
    """도구 제한(600초)에 닿기 전에 끝나도록 기본 540초, 더 길게 줘도 540초까지만 기다린다."""
    seen = []
    real = runner.run_script

    def spy(*args, **kwargs):
        seen.append(kwargs["timeout"])
        return real(*args, **kwargs)

    monkeypatch.setattr(runner, "run_script", spy)
    s = kit_tmp.runtime / "b.py"
    s.write_text("print(1)")
    r = run_build_script(str(s))
    assert r["ok"] and seen == [540] and "540초" not in r["summary"]
    r = run_build_script(str(s), timeout=900)
    assert r["ok"] and seen == [540, 540] and "540초" in r["summary"] and "900초" in r["summary"]
    assert inspect.signature(run_build_script).parameters["timeout"].default == 540


def test_run_build_script_timeout(kit_tmp):
    s = kit_tmp.runtime / "slow.py"
    s.write_text("import time; time.sleep(30)")
    r = run_build_script(str(s), timeout=2)
    assert not r["ok"] and "2초" in r["summary"]


# ---- 등록·옵션 표 ----

def test_server_registers_docs_tools():
    server = build_server()
    names = {"hwpx_outline", "hwpx_styles", "mark_edits", "finalize_black", "wrap_estimate", "diagram_demo",
             "run_build_script", "hwpx_inventory"}
    assert names <= tool_names(server)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert all(re.search("[가-힣]", tools[n].description or "") for n in names)
    assert "원본 보호" in tools["run_build_script"].description


def test_group_constant():
    from p2s_mcp import tools_docs
    assert tools_docs.GROUP == "extra"


def test_script_options_name_real_scripts():
    for rel, options in SCRIPT_OPTIONS.items():
        source = (paths.skills_dir() / rel).read_text(encoding="utf-8")
        assert all(f'"{o}"' in source or f"'{o}'" in source for o in options), rel
    assert SCRIPT_OPTIONS["p2s-updating-yearly-hwp-docs/scripts/wrap_est.py"] == {"--cap1", "--cap2", "--prefix", "-a"}
    assert len(SCRIPT_OPTIONS) == 7


def test_mark_edits_refuses_bad_color(sample_hwpx, kit_tmp):
    for bad in ("red", '#00"FF', "#0000FF\n", 5):
        out = kit_tmp.job / "결과" / "c.hwpx"
        r = mark_edits(str(sample_hwpx), {**BLUE, "color": bad}, str(out))
        assert not r["ok"] and "color" in r["summary"] and not out.exists()
    assert not list((paths.mcp_dir() / "tmp").glob("*.json"))
