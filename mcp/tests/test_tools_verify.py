"""검증 도구(tools_verify) 시험.

한글이 필요 없는 시험은 가짜 키트(fake_kit)를 쓴다. 진짜 검증 스크립트를 복사해 두고 hwp.py와 hwp_com.py만
가짜로 바꾼 것이다. 가짜 hwp.py는 한글 없이 결과 모양만 흉내 내고, 보안 모듈 값 대신 mcp_dir() 안의 표시 파일을 쓴다.
"""

import asyncio
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from mcp.server.fastmcp import Image

from conftest import JOB_NAME, KIT, SECOND_BODY_TEXT, _table_para, make_duplicate_entry_copy, tool_names
from p2s_mcp import paths, preview, runner, tools_verify
from p2s_mcp.pagefit import room_by_page
from p2s_mcp.results import sha12
from p2s_mcp.server import build_server
from p2s_mcp.tools_verify import (SCRIPT_OPTIONS, check_pdf, dump_tables, hangul_convert, hangul_verify,
                                  hwpx_doctor, render_pages, text_diff, verify_all)

# 실제 작업/ 폴더를 대조하지 않도록 모든 시험이 kit_tmp(임시 작업 폴더)를 쓴다
pytestmark = pytest.mark.usefixtures("kit_tmp")

VERIFY_REL = Path(".claude") / "skills" / "p2s-hwpx-verify" / "scripts"
REPORT_KEYS = {"file", "sha12", "doctor", "hangul", "pngs", "room_mm", "check_pdf", "text_diff", "not_run", "todo"}
TODO = "바뀐 쪽 그림(pngs)은 직접 열어 보세요"

FAKE_HWP = '''"""가짜 hwp.py(시험용). 한글 없이 결과 모양만 흉내 낸다. 환경 변수 FAKE_HWP: ok | left | sleep | touch"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

mode, source, workdir = sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve()
behaviour = os.environ.get("FAKE_HWP", "ok")
registered = Path(os.environ["FAKE_REG"])
workdir.mkdir()  # 진짜 hwp.py처럼 이미 있는 작업 폴더는 쓰지 않는다
if behaviour in ("left", "sleep"):
    registered.write_text("1", encoding="utf-8")
if behaviour == "sleep":
    time.sleep(60)
if behaviour == "touch":  # 한글로 여는 동안 다른 프로그램(사용자)이 FAKE_TOUCH 파일을 저장한다
    subprocess.run([sys.executable, "-c", "import sys; open(sys.argv[1], 'w').write('saved')",
                    os.environ["FAKE_TOUCH"]], check=True)
import pymupdf
pdf = workdir / "result.pdf"
shutil.copyfile(os.environ["FAKE_PDF"], pdf)
text = workdir / "result.txt"
text.write_text("글", encoding="utf-16")
outputs = {"pdf": str(pdf), "text": str(text)}
if mode == "convert":
    converted = workdir / "converted.hwpx"
    shutil.copyfile(os.environ["FAKE_HWPX"], converted)
    outputs["hwpx"] = str(converted)
with pymupdf.open(pdf) as doc:
    pages = doc.page_count
left = registered.exists()
status = "COM_FAILED" if left else "COM_OK"
print(json.dumps({"status": status, "pages": pages, "text_exact": True if mode == "convert" else None,
                  "error": None, "source_unchanged": True, "existing_hwp_preserved": True,
                  "module_registered_after": left, "outputs": outputs}, ensure_ascii=False))
sys.exit(0 if status == "COM_OK" else 1)
'''

FAKE_HWP_COM = '''"""가짜 hwp_com.py(시험용). 보안 모듈 값 대신 FAKE_REG 표시 파일을 쓴다."""
import os
from pathlib import Path


def module_registered():
    return Path(os.environ["FAKE_REG"]).exists()


def unregister_module():
    Path(os.environ["FAKE_REG"]).unlink(missing_ok=True)
'''


@pytest.fixture
def fake_kit(kit_tmp, tmp_path, monkeypatch, sample_pdf, sample_hwpx):
    root = tmp_path / "가짜 키트"
    scripts = root / VERIFY_REL
    scripts.mkdir(parents=True)
    for name in ("hwpx_doctor.py", "render.py", "check_pdf.py", "textdiff.py", "dump_tables.py"):
        shutil.copyfile(KIT / VERIFY_REL / name, scripts / name)
    (scripts / "hwp.py").write_text(FAKE_HWP, encoding="utf-8")
    (scripts / "hwp_com.py").write_text(FAKE_HWP_COM, encoding="utf-8")
    marker = paths.mcp_dir() / "fake_module_registered"  # mcp_dir()는 스크립트가 마음대로 써도 되는 곳
    monkeypatch.setenv("P2S_KIT_ROOT", str(root))
    monkeypatch.setenv("FAKE_REG", str(marker))
    monkeypatch.setenv("FAKE_PDF", str(sample_pdf))
    monkeypatch.setenv("FAKE_HWPX", str(sample_hwpx))
    monkeypatch.setenv("FAKE_HWP", "ok")
    return SimpleNamespace(root=root, marker=marker)


def _sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _index_lines(kit_tmp) -> list[dict]:
    text = (kit_tmp.runtime / "mcp" / "verify_index.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def _edited_hwpx(src: Path, dst: Path, old: str, new: str) -> Path:
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "Contents/section0.xml":
                data = data.replace(old.encode("utf-8"), new.encode("utf-8"))
            zout.writestr(info, data)
    return dst


# ---- 계획서의 시험 ----

def test_doctor_ok(sample_hwpx):
    r = hwpx_doctor(str(sample_hwpx))
    assert r["ok"] and r["findings"] is not None
    assert "spike" not in r and "server_python" not in json.dumps(r)


def test_doctor_broken(tmp_path, sample_hwpx):
    broken = make_duplicate_entry_copy(sample_hwpx, tmp_path)       # 같은 이름 항목 두 번
    r = hwpx_doctor(str(broken))
    assert not r["ok"] and "duplicate-entry" in json.dumps(r, ensure_ascii=False)


def test_render_pages_images_only_when_asked(long_pdf, tmp_path):
    res = render_pages(str(long_pdf), out_dir=str(tmp_path / "png"))
    assert len(res) == 1 and len(res[0]["pages"]) == 40
    res = render_pages(str(long_pdf), out_dir=str(tmp_path / "png2"), show=[1, 2, 3, 4, 5, 6])
    assert len(res) == 5 and "4쪽" in res[0]["summary"]


def test_check_pdf_words(sample_pdf):
    assert not check_pdf(str(sample_pdf), words=["표"], from_page=1)["ok"]


def test_text_diff_same(sample_hwpx):
    assert text_diff(str(sample_hwpx), str(sample_hwpx))["same"]


@pytest.mark.hangul
def test_hangul_verify_real(sample_hwpx):
    r = hangul_verify(str(sample_hwpx))
    assert r["ok"] and r["pages"] >= 1 and r["module_registered_after"] is False and r["existing_hwp_preserved"]


@pytest.mark.hangul
def test_verify_all_reports_not_run_on_doctor_error(tmp_path, sample_hwpx):
    r = verify_all(str(make_duplicate_entry_copy(sample_hwpx, tmp_path)))
    assert "hangul" in r["report"]["not_run"]


# ---- 더한 시험: 정적 검사·그림·글자·글 대조·표 ----

def test_render_pages_shows_images_of_chosen_pages(long_pdf, tmp_path):
    res = render_pages(str(long_pdf), out_dir=str(tmp_path / "png"), show=[3, 1])
    assert len(res) == 3 and all(isinstance(x, Image) for x in res[1:])
    assert [Path(x.path).name for x in res[1:]] == ["p3.png", "p1.png"]
    first = res[0]["pages"][0]
    assert first["page"] == 1 and Path(first["png"]) == tmp_path / "png" / "p1.png"
    assert isinstance(first["content_end_pct"], float) and "room_mm" not in first


def test_render_pages_default_out_dir_is_new_folder(tmp_path, sample_pdf):
    pdf = tmp_path / "result.pdf"
    shutil.copyfile(sample_pdf, pdf)
    a = render_pages(str(pdf))
    b = render_pages(str(pdf))
    assert {Path(p["png"]).parent for p in a[0]["pages"]} == {tmp_path / "png"}
    assert {Path(p["png"]).parent for p in b[0]["pages"]} == {tmp_path / "png_02"}


def test_render_pages_refuses_folder_with_pictures(tmp_path, sample_pdf):
    out = tmp_path / "그림"
    out.mkdir()
    (out / "p1.png").write_bytes(b"old")
    r = render_pages(str(sample_pdf), out_dir=str(out))
    assert r["ok"] is False and "이미 그림이 있는 폴더예요. 다른 폴더를 주거나 비워 두세요" in r["summary"]
    assert (out / "p1.png").read_bytes() == b"old" and not (out / "p2.png").exists()


def test_render_pages_refuses_original_folder(kit_tmp, sample_pdf):
    r = render_pages(str(sample_pdf), out_dir=str(kit_tmp.job / "원본" / "png"))
    assert r["ok"] is False and "원본" in r["summary"] and not (kit_tmp.job / "원본" / "png").exists()


def test_render_pages_room_mm_with_hwpx(tmp_path, sample_pdf, sample_hwpx):
    res = render_pages(str(sample_pdf), out_dir=str(tmp_path / "png"), hwpx=str(sample_hwpx))
    assert [p["room_mm"] for p in res[0]["pages"]] == room_by_page(sample_pdf, sample_hwpx)


def test_check_pdf_passes_clean_pdf(sample_pdf):
    r = check_pdf(str(sample_pdf), from_page=3)
    assert r["ok"] and r["result"] == "OK"


def test_check_pdf_refuses_comma_in_word(sample_pdf):
    r = check_pdf(str(sample_pdf), words=["가,나"])
    assert r["ok"] is False and "쉼표" in r["summary"]


def test_text_diff_finds_changed_paragraph(tmp_path, sample_hwpx):
    after = _edited_hwpx(sample_hwpx, tmp_path / "after.hwpx", SECOND_BODY_TEXT, "바뀐 문단입니다.")
    r = text_diff(str(sample_hwpx), str(after))
    assert r["ok"] and r["same"] is False
    assert "-" + SECOND_BODY_TEXT in r["diff"] and "+바뀐 문단입니다." in r["diff"]


def test_dump_tables(sample_hwpx):
    r = dump_tables(str(sample_hwpx))
    assert r["ok"] and r["tables"] == 1 and "칸11 | 칸12 | 칸13" in r["stdout"]


def test_missing_file_is_polite_result(tmp_path):
    r = hwpx_doctor(str(tmp_path / "없는 파일.hwpx"))
    assert r["ok"] is False and "없어요" in r["summary"]


# ---- 더한 시험: 한글 도구(가짜 키트) ----

def test_hangul_verify_workdir_and_index(fake_kit, kit_tmp, sample_hwpx):
    r1 = hangul_verify(str(sample_hwpx))
    r2 = hangul_verify(str(sample_hwpx))
    assert r1["ok"] and r1["status"] == "COM_OK" and r1["pages"] == 2
    assert r1["module_registered_after"] is False and r1["existing_hwp_preserved"] is True
    assert "module_cleanup" not in r1
    base = kit_tmp.runtime / "hwp" / "misc"
    assert Path(r1["workdir"]) == base / "sample_vr01" and Path(r2["workdir"]) == base / "sample_vr02"
    assert Path(r1["pdf"]).is_file() and Path(r1["text"]).is_file()
    assert {o["path"] for o in r1["outputs"]} == {r1["pdf"], r1["text"]}
    digest = _sha256(sample_hwpx)
    assert _index_lines(kit_tmp) == [{"sha256": digest, "workdir": r1["workdir"], "pages": 2},
                                     {"sha256": digest, "workdir": r2["workdir"], "pages": 2}]


def test_hangul_verify_job_file_uses_job_folder_and_hooks(fake_kit, kit_tmp, sample_hwpx, monkeypatch):
    calls = []
    monkeypatch.setattr(tools_verify, "on_verify_start", lambda job, src: calls.append(("start", job)))
    monkeypatch.setattr(tools_verify, "on_verify_done", lambda job, src, result: calls.append(("done", job)))
    doc = kit_tmp.job / "결과" / ("가" * 45 + ".hwpx")
    shutil.copyfile(sample_hwpx, doc)
    r = hangul_verify(str(doc))
    assert r["ok"] and Path(r["workdir"]) == kit_tmp.runtime / "hwp" / JOB_NAME / ("가" * 40 + "_vr01")
    assert calls == [("start", JOB_NAME), ("done", JOB_NAME)]
    hangul_verify(str(sample_hwpx))  # 작업 파일이 아니면 훅을 부르지 않는다
    assert len(calls) == 2


def test_hangul_module_left_is_cleaned(fake_kit, sample_hwpx, monkeypatch, kit_tmp):
    monkeypatch.setenv("FAKE_HWP", "left")
    r = hangul_verify(str(sample_hwpx))
    assert r["ok"] is False and r["module_registered_after"] is True and r["module_cleanup"] == "해제함"
    assert not fake_kit.marker.exists()
    assert not (kit_tmp.runtime / "mcp" / "verify_index.jsonl").exists()  # 실패한 확인은 쪽수 기록에 넣지 않는다


def test_hangul_timeout_cleans_module(fake_kit, sample_hwpx, monkeypatch):
    monkeypatch.setenv("FAKE_HWP", "sleep")
    monkeypatch.setattr(tools_verify, "HANGUL_TIMEOUT", 3)
    r = hangul_verify(str(sample_hwpx))
    assert r["ok"] is False and r["status"] == "TIMEOUT" and r["module_cleanup"] == "해제함"
    assert "실패" in r["summary"] and not fake_kit.marker.exists()


def test_user_save_during_hangul_keeps_success(fake_kit, kit_tmp, sample_hwpx, monkeypatch):
    """한글로 여는 동안 사용자가 같은 작업의 다른 파일을 저장해도 확인은 성공이다. 바뀐 파일은 경고로만 알린다."""
    saved = kit_tmp.job / "결과" / "사용자가 고친 판.hwpx"
    saved.write_bytes(b"old")
    monkeypatch.setenv("FAKE_HWP", "touch")
    monkeypatch.setenv("FAKE_TOUCH", str(saved))
    doc = kit_tmp.job / "결과" / "20261128_시험_v1.hwpx"
    shutil.copyfile(sample_hwpx, doc)
    r = hangul_verify(str(doc))
    assert saved.read_text() == "saved"
    assert r["ok"] and r["status"] == "COM_OK" and r["pages"] == 2
    assert r["warnings"] == [f"{runner.NOTICE}: {saved}"] and r["summary"].startswith("⚠ 한글로 열었어요")
    state = json.loads((preview.preview_dir(JOB_NAME) / "state.json").read_text(encoding="utf-8"))
    assert state["status"] == "확인 끝 — v1 · 쪽수 2"


def test_hangul_convert_result(fake_kit, kit_tmp, tmp_path):
    hwp = tmp_path / "옛 문서.hwp"
    hwp.write_bytes(b"fake")
    r = hangul_convert(str(hwp))
    assert r["ok"] and Path(r["converted"]).name == "converted.hwpx" and Path(r["converted"]).is_file()
    assert Path(r["workdir"]) == kit_tmp.runtime / "hwp" / "misc" / "옛 문서_cv01"


def test_hangul_tools_check_file_kind(tmp_path, sample_hwpx):
    hwp = tmp_path / "a.hwp"
    hwp.write_bytes(b"x")
    r = hangul_verify(str(hwp))
    assert r["ok"] is False and "hangul_convert" in r["summary"]
    r = hangul_convert(str(sample_hwpx))
    assert r["ok"] is False and ".hwp" in r["summary"]


# ---- 더한 시험: 한 번에 검증 ----

def test_verify_all_report_and_index(fake_kit, kit_tmp, tmp_path, sample_hwpx):
    after = tmp_path / "v2.hwpx"
    shutil.copyfile(sample_hwpx, after)
    r = verify_all(str(after), compare_to=str(sample_hwpx), words=["없는낱말"])
    rep = r["report"]
    assert set(rep) == REPORT_KEYS
    assert rep["file"] == str(after) and rep["sha12"] == sha12(after) and rep["doctor"]["ok"] is True
    assert rep["hangul"] == {"status": "COM_OK", "pages_before": 2, "pages_after": 2,
                             "module_registered_after": False, "existing_hwp_preserved": True}
    assert len(rep["pngs"]) == 2 and all(Path(p).is_file() for p in rep["pngs"])
    assert len(rep["room_mm"]) == 2 and all(isinstance(x, float) for x in rep["room_mm"])
    assert set(rep["check_pdf"]) >= {"ok", "result"} and rep["text_diff"]["same"] is True
    assert rep["not_run"] == [] and rep["todo"] == TODO
    # compare_to는 이제 쪽수 기록에 있다. 다시 부르면 그것은 한글로 다시 열지 않는다
    verify_all(str(after), compare_to=str(sample_hwpx))
    misc = kit_tmp.runtime / "hwp" / "misc"
    assert sorted(d.name for d in misc.iterdir()) == ["sample_vr01", "v2_vr01", "v2_vr02"]


def test_verify_all_skips_second_hangul_when_compare_to_timed_out(fake_kit, kit_tmp, tmp_path, sample_hwpx,
                                                                 monkeypatch):
    """비교할 판을 여는 데 시간이 다 갔으면 이번 판은 한글로 다시 열지 않는다(두 번이면 도구 제한 600초를 넘는다)."""
    monkeypatch.setenv("FAKE_HWP", "sleep")
    monkeypatch.setattr(tools_verify, "HANGUL_TIMEOUT", 3)
    after = tmp_path / "v2.hwpx"
    shutil.copyfile(sample_hwpx, after)
    r = verify_all(str(after), compare_to=str(sample_hwpx))
    rep = r["report"]
    assert sorted(d.name for d in (kit_tmp.runtime / "hwp" / "misc").iterdir()) == ["sample_vr01"]  # 한 번만 열었다
    assert r["ok"] is False and rep["hangul"] == "미확인" and rep["pngs"] == "미확인"
    assert rep["not_run"] == ["hangul", "render", "check_pdf"]
    assert "이번 판은 한글로 열지 않았어요" in r["summary"] and "hangul_verify" in r["summary"]
    assert rep["text_diff"]["same"] is True  # 한글이 필요 없는 글 대조는 돈다
    assert not fake_kit.marker.exists()  # 끊긴 한글 작업의 보안 모듈 값은 정리했다


def test_verify_all_without_compare_to(fake_kit, sample_hwpx):
    r = verify_all(str(sample_hwpx))
    rep = r["report"]
    assert rep["hangul"]["pages_before"] == "미확인" and rep["text_diff"] == "미확인"
    assert rep["not_run"] == ["text_diff"] and "미확인" in r["summary"]


def test_verify_all_stops_after_doctor_error(tmp_path, sample_hwpx):
    r = verify_all(str(make_duplicate_entry_copy(sample_hwpx, tmp_path)))
    rep = r["report"]
    assert r["ok"] is False and set(rep) == REPORT_KEYS
    assert rep["doctor"]["ok"] is False and rep["not_run"] == ["hangul", "render", "check_pdf", "text_diff"]
    assert all(rep[k] == "미확인" for k in ("hangul", "pngs", "room_mm", "check_pdf", "text_diff"))


@pytest.mark.hangul
def test_verify_all_real_with_compare_to(kit_tmp, sample_hwpx):
    after = kit_tmp.job / "결과" / "시험_v2.hwpx"
    shutil.copyfile(sample_hwpx, after)
    r = verify_all(str(after), compare_to=str(sample_hwpx))
    rep = r["report"]
    assert rep["doctor"]["ok"] and rep["hangul"]["status"] == "COM_OK"
    assert rep["hangul"]["pages_before"] == rep["hangul"]["pages_after"] >= 1
    assert rep["hangul"]["module_registered_after"] is False and rep["hangul"]["existing_hwp_preserved"] is True
    assert rep["pngs"] and all(Path(p).is_file() for p in rep["pngs"]) and rep["text_diff"]["same"] is True
    assert "hangul" not in rep["not_run"] and "render" not in rep["not_run"]


# ---- 더한 시험: 출력이 길어 runner가 잘랐을 때(리뷰 고침 1) ----

HALF_RENDER = '''"""첫 쪽 그림만 만드는 render.py(시험용)."""
import sys
from pathlib import Path

import pymupdf

pdf, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
pymupdf.open(pdf)[0].get_pixmap().save(out / "p1.png")
print("page 1: content ends at 10.0% of page height -> " + str(out / "p1.png"))
'''


def _varied_pdf(path: Path, count: int) -> Path:
    """쪽마다 글 높이가 다른 PDF(k쪽 글은 60 + (k % 10) * 60pt)."""
    doc = pymupdf.open()
    for k in range(1, count + 1):
        doc.new_page(width=595, height=842).insert_text((72, 60 + (k % 10) * 60), f"{k}쪽", fontname="korea",
                                                        fontsize=12)
    doc.save(path)
    doc.close()
    return path


def test_render_pages_long_output_lists_every_page(kit_tmp, tmp_path, sample_hwpx):
    pdf = _varied_pdf(tmp_path / "long.pdf", 120)
    out = tmp_path / ("긴 이름·그림 폴더 " * 6).strip()  # 줄마다 긴 경로가 찍혀 render.py 출력이 2만 자를 넘는다
    res = render_pages(str(pdf), out_dir=str(out), hwpx=str(sample_hwpx))
    assert list((kit_tmp.runtime / "mcp" / "out").iterdir())  # 출력이 실제로 잘려 전체가 파일로 남았다
    pages = res[0]["pages"]
    assert res[0]["ok"] and [p["page"] for p in pages] == list(range(1, 121))
    assert all(Path(p["png"]) == out / f"p{p['page']}.png" and Path(p["png"]).is_file() for p in pages)
    assert all(isinstance(p["content_end_pct"], float) for p in pages)
    assert pages[44]["content_end_pct"] > pages[49]["content_end_pct"]  # 45쪽(360pt) > 50쪽(60pt): 가운데 쪽도 제 값
    assert [p["room_mm"] for p in pages] == room_by_page(pdf, sample_hwpx)  # 남은 공간은 쪽 번호로 맞춘다


def test_render_pages_fails_when_pictures_are_missing(fake_kit, tmp_path, sample_pdf):
    (fake_kit.root / VERIFY_REL / "render.py").write_text(HALF_RENDER, encoding="utf-8")
    r = render_pages(str(sample_pdf), out_dir=str(tmp_path / "png"))
    assert r["ok"] is False and "PDF는 2쪽인데 그림은 1장만 생겼어요" in r["summary"]


def test_dump_tables_counts_all_tables_when_output_is_long(tmp_path, sample_hwpx):
    many = _edited_hwpx(sample_hwpx, tmp_path / "many.hwpx", "</hs:sec>",
                        "".join(_table_para(4000000000 + i * 100) for i in range(220)) + "</hs:sec>")
    r = dump_tables(str(many))
    assert r["ok"] and r["tables"] == 221 and "줄임" in r["stdout"]
    assert "내용이 길어서 일부만 보여요. 전체는 full_output 파일에 있어요" in r["summary"]
    assert Path(r["full_output"]).read_text(encoding="utf-8").count("=== 표") == 221


def test_text_diff_counts_from_full_output_when_long(tmp_path, sample_hwpx, monkeypatch):
    monkeypatch.setattr(runner, "_TRIM_OVER", 120)  # 짧은 diff도 잘리게 한다
    monkeypatch.setattr(runner, "_TRIM_KEEP", 30)
    after = _edited_hwpx(sample_hwpx, tmp_path / "after.hwpx", SECOND_BODY_TEXT, "바뀐 문단입니다.")
    r = text_diff(str(sample_hwpx), str(after))
    assert r["ok"] and r["same"] is False and "바뀐 줄 2개" in r["summary"] and "full_output" in r
    assert "줄임" in r["diff"] and "+바뀐 문단입니다." in Path(r["full_output"]).read_text(encoding="utf-8")


# ---- 더한 시험: 미리보기 훅·쪽수 기록은 결과를 잃지 않는다(리뷰 고침 1) ----

def test_hook_failure_keeps_result_and_done_hook_runs(fake_kit, kit_tmp, sample_hwpx, monkeypatch):
    calls = []

    def broken_start(job, src):
        calls.append("start")
        raise RuntimeError("미리보기 고장")

    monkeypatch.setattr(tools_verify, "on_verify_start", broken_start)
    monkeypatch.setattr(tools_verify, "on_verify_done", lambda job, src, result: calls.append(("done", result["ok"])))
    doc = kit_tmp.job / "결과" / "a.hwpx"
    shutil.copyfile(sample_hwpx, doc)
    r = hangul_verify(str(doc))
    assert r["ok"] and calls == ["start", ("done", True)]
    assert any("미리보기 고장" in w for w in r["warnings"])


def test_done_hook_runs_even_when_verify_raises(fake_kit, kit_tmp, sample_hwpx, monkeypatch):
    calls = []
    monkeypatch.setattr(tools_verify, "on_verify_done", lambda job, src, result: calls.append(result["ok"]))

    def broken(*args, **kwargs):
        raise RuntimeError("뜻밖")

    monkeypatch.setattr(tools_verify, "_hangul_result", broken)
    doc = kit_tmp.job / "결과" / "a.hwpx"
    shutil.copyfile(sample_hwpx, doc)
    with pytest.raises(RuntimeError):
        hangul_verify(str(doc))
    assert calls == [False]


def test_index_write_failure_keeps_success(fake_kit, sample_hwpx, monkeypatch):
    def full_disk(*args):
        raise OSError("디스크가 가득 찼어요")

    monkeypatch.setattr(tools_verify, "_index_add", full_disk)
    r = hangul_verify(str(sample_hwpx))
    assert r["ok"] and r["pages"] == 2 and any("verify_index" in w for w in r["warnings"])


# ---- 더한 시험: 서버 등록·옵션 표 ----

def test_server_registers_verify_tools():
    server = build_server()
    assert {"hwpx_doctor", "hangul_verify", "hangul_convert", "render_pages", "check_pdf", "text_diff",
            "dump_tables", "verify_all"} <= tool_names(server)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert all(re.search("[가-힣]", t.description or "") for t in tools.values())
    desc = tools["hangul_verify"].description
    assert "복사본" in desc and "사용자" in desc


def test_script_options_name_real_scripts():
    for rel, options in SCRIPT_OPTIONS.items():
        source = (paths.skills_dir() / rel).read_text(encoding="utf-8")
        assert all(f'"{o}"' in source for o in options), rel
    assert SCRIPT_OPTIONS["p2s-hwpx-verify/scripts/check_pdf.py"] == {"--words", "--from-page", "--src", "-v"}
