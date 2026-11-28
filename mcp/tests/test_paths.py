import zipfile

import pymupdf
import pytest

from conftest import (FIRST_WORD, KIT, edge_dump_dom, edited_copy_of, make_duplicate_entry_copy,
                      write_script)
from p2s_mcp import paths


def test_tests_never_use_real_kit_folders(tmp_path):
    """kit_tmp를 쓰지 않는 시험도 진짜 .runtime/·작업/·docs/ 대신 임시 폴더를 쓴다.
    (진짜 사용 기록 usage.jsonl에 시험 기록이 쌓이거나 진짜 작업 폴더의 해시를 구하지 않게)"""
    real = {paths.norm_parts(KIT / name) for name in (".runtime", "작업", "docs")}
    used = {paths.norm_parts(p) for p in (paths.runtime_dir(), paths.jobs_dir(), paths.docs_dir())}
    assert not used & real  # 이 검사가 먼저다. 실패하면 아래 도구를 부르지 않는다
    from p2s_mcp.tools_verify import hwpx_doctor
    hwpx_doctor(str(tmp_path / "없는 파일.hwpx"))  # 사용 기록을 남기는 도구
    assert (paths.mcp_dir() / "usage.jsonl").is_file()


def test_job_of_detects_job(kit_tmp):
    f = kit_tmp.job / "결과" / "20261128_계획서_v1.hwpx"
    assert paths.job_of(f) == "01_시험 작업·가"


def test_job_of_outside(tmp_path):
    assert paths.job_of(tmp_path / "x.hwpx") is None


def test_script_missing_message():
    with pytest.raises(FileNotFoundError, match="setup.ps1"):
        paths.script("없는/스크립트.py")


def test_script_exists():
    assert paths.script("hwpx/scripts/create_document.py").is_file()


def test_env_read_at_call_time(kit_tmp):
    assert paths.jobs_dir() == kit_tmp.jobs
    assert paths.runtime_dir() == kit_tmp.runtime
    assert paths.docs_dir() == kit_tmp.docs
    assert paths.mcp_dir() == kit_tmp.runtime / "mcp" and paths.mcp_dir().is_dir()


def test_default_kit_root_has_skills():
    assert paths.skills_dir().is_dir()


def test_tmp_kit_docs(tmp_kit_docs):
    assert tmp_kit_docs.name == "MCP_보완목록.md" and tmp_kit_docs.is_file()


def test_sample_hwpx_has_table(sample_hwpx):
    xml = zipfile.ZipFile(sample_hwpx).read("Contents/section0.xml")
    assert b"<hp:tbl" in xml
    assert xml.decode("utf-8").count(FIRST_WORD) == 1


def test_sample_pdf_shape(sample_pdf):
    doc = pymupdf.open(sample_pdf)
    assert len(doc) == 2
    assert "표" in doc[1].get_text()
    tables = doc[1].find_tables().tables
    assert len(tables) == 1
    assert len(tables[0].cells) == 9


def test_long_pdf(long_pdf):
    assert len(pymupdf.open(long_pdf)) == 40


def test_helpers(tmp_path, sample_hwpx, sample_pdf):
    s = write_script(tmp_path / "s", "print('안녕')\n")
    assert s.read_text(encoding="utf-8") == "print('안녕')\n"
    dup = make_duplicate_entry_copy(sample_hwpx, tmp_path / "d")
    names = zipfile.ZipFile(dup).namelist()
    assert names.count("Contents/section0.xml") == 2
    ed = edited_copy_of(sample_pdf, 1, tmp_path / "e")
    assert "덧붙인 줄" in pymupdf.open(ed)[0].get_text()


def test_tool_names():
    from mcp.server.fastmcp import FastMCP
    from conftest import tool_names

    server = FastMCP("t")

    @server.tool()
    def hello() -> str:
        return "x"

    assert tool_names(server) == {"hello"}


@pytest.mark.browser
def test_edge_dump_dom(tmp_path):
    f = tmp_path / "a.html"
    f.write_text("<html><body><p id='x'></p><script>document.getElementById('x').textContent='ok'</script></body></html>", encoding="utf-8")
    assert ">ok<" in edge_dump_dom(f)
