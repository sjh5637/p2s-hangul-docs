"""MCP 시험 바탕. 진짜 작업/·.runtime/·docs/는 건드리지 않는다. 모든 시험이 임시 폴더를 쓰고
(isolated_kit_dirs), 작업 폴더 모양이 필요한 시험은 kit_tmp를 쓴다."""

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import warnings
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

KIT = Path(__file__).resolve().parents[2]
VENV_PYTHON = KIT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
BUILD_HWPX = KIT / ".claude" / "skills" / "hwpx" / "scripts" / "build_hwpx.py"
BASE_SECTION = KIT / ".claude" / "skills" / "hwpx" / "templates" / "base" / "Contents" / "section0.xml"

JOB_NAME = "01_시험 작업·가"
FIRST_WORD = "가나다라"  # sample_hwpx 첫 문단의 첫 낱말(문서 안에서 한 번만 나온다)
MAIN_BODY_TEXT = f"{FIRST_WORD} 시험용 첫 문단입니다."
SECOND_BODY_TEXT = "두 번째 문단입니다."

_GATES = {"hangul": "P2S_TEST_HANGUL", "browser": "P2S_TEST_BROWSER"}


def pytest_collection_modifyitems(config, items):
    for item in items:
        for marker, env in _GATES.items():
            if marker in item.keywords and os.environ.get(env) != "1":
                item.add_marker(pytest.mark.skip(reason=f"{env}=1일 때만 돌아요"))


def _point_kit_dirs(mp: pytest.MonkeyPatch, base: Path) -> Path:
    for env, name in (("P2S_JOBS_DIR", "작업"), ("P2S_RUNTIME_DIR", ".runtime"), ("P2S_DOCS_DIR", "docs")):
        (base / name).mkdir()
        mp.setenv(env, str(base / name))
    return base


@pytest.fixture(scope="session", autouse=True)
def isolated_session(tmp_path_factory):
    """모듈·세션 범위 픽스처는 아래 함수 범위 격리보다 먼저 만들어진다. 그때도 진짜 작업/·.runtime/·docs/와
    서버를 켤 때 도는 정리 스레드에 닿지 않게 세션 전체에 먼저 걸어 둔다(함수 범위 격리가 시험마다 다시 바꾼다)."""
    from p2s_mcp import server
    with pytest.MonkeyPatch.context() as mp:
        _point_kit_dirs(mp, tmp_path_factory.mktemp("session_kit_dirs"))
        mp.setattr(server, "start_housekeeping", lambda: None)
        yield


@pytest.fixture(autouse=True)
def isolated_kit_dirs(tmp_path_factory, monkeypatch):
    """모든 시험이 진짜 작업/·.runtime/·docs/ 대신 시험마다 새 임시 폴더를 쓴다. 도구를 부르면 사용 기록
    (usage.jsonl)과 해시 캐시가 쌓이고 실행 전후 대조가 작업 폴더 전체를 읽기 때문이다.
    kit_tmp를 쓰는 시험은 kit_tmp가 이 값을 다시 바꾼다(자동 픽스처가 먼저 돈다)."""
    return _point_kit_dirs(monkeypatch, tmp_path_factory.mktemp("kit_dirs"))


@pytest.fixture(autouse=True)
def housekeeping_calls(monkeypatch):
    """build_server()가 켤 때 띄우는 정리 스레드를 막고, 몇 번 불렸는지만 센다.
    그 스레드는 작업 폴더 전체의 해시를 구하므로 시험 중에 진짜 작업/ 폴더를 읽게 된다."""
    from p2s_mcp import server
    calls: list[int] = []
    monkeypatch.setattr(server, "start_housekeeping", lambda: calls.append(1))
    return calls


@pytest.fixture
def kit_tmp(tmp_path, monkeypatch):
    jobs = tmp_path / "작업"
    runtime = tmp_path / ".runtime"
    docs = tmp_path / "docs"
    # 시험 동안의 "시스템 임시 폴더". 진짜 %TEMP%를 건드리지 않고, 실행 전부터 있던 임시 파일을
    # 덮어쓰지 못하는지 시험할 수 있게 작업 폴더와 따로 둔다.
    temp = tmp_path / "tmp"
    job = jobs / JOB_NAME
    for sub in ("원본", "결과", "참고"):
        (job / sub).mkdir(parents=True)
    runtime.mkdir()
    docs.mkdir()
    temp.mkdir()
    monkeypatch.setenv("P2S_JOBS_DIR", str(jobs))
    monkeypatch.setenv("P2S_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("P2S_DOCS_DIR", str(docs))
    monkeypatch.setenv("TEMP", str(temp))
    monkeypatch.setenv("TMP", str(temp))
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    return SimpleNamespace(jobs=jobs, job=job, runtime=runtime, docs=docs, temp=temp)


@pytest.fixture
def tmp_kit_docs(kit_tmp):
    path = kit_tmp.docs / "MCP_보완목록.md"
    path.write_text("# MCP 보완 목록\n", encoding="utf-8")
    return path


_LINESEG = ('<hp:linesegarray><hp:lineseg textpos="0" vertpos="0" vertsize="1000" textheight="1000" '
            'baseline="850" spacing="600" horzpos="0" horzsize="{w}" flags="393216"/></hp:linesegarray>')


def _para(pid: int, text: str, width: int = 42520) -> str:
    return (f'<hp:p id="{pid}" paraPrIDRef="0" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">'
            f'<hp:run charPrIDRef="0"><hp:t>{text}</hp:t></hp:run>{_LINESEG.format(w=width)}</hp:p>')


def _table_para(pid: int) -> str:
    rows = []
    for r in range(3):
        cells = []
        for c in range(3):
            cells.append(
                f'<hp:tc borderFillIDRef="3"><hp:cellAddr colAddr="{c}" rowAddr="{r}"/>'
                '<hp:cellSpan colSpan="1" rowSpan="1"/><hp:cellSz width="14173" height="2400"/>'
                '<hp:cellMargin left="283" right="283" top="141" bottom="141"/>'
                '<hp:subList id="" textDirection="HORIZONTAL" lineWrap="BREAK" vertAlign="CENTER" '
                'linkListIDRef="0" linkListNextIDRef="0" textWidth="13607" fieldName="">'
                f'{_para(pid + 10 + r * 3 + c, f"칸{r + 1}{c + 1}", 13607)}'
                '</hp:subList></hp:tc>')
        rows.append("<hp:tr>" + "".join(cells) + "</hp:tr>")
    tbl = ('<hp:tbl id="1000000099" zOrder="0" numberingType="TABLE" textWrap="TOP_AND_BOTTOM" '
           'textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" pageBreak="CELL" repeatHeader="0" '
           'cellSpacing="0" borderFillIDRef="3" noAdjust="0" rowCnt="3" colCnt="3">'
           '<hp:sz width="42520" widthRelTo="ABSOLUTE" height="7200" heightRelTo="ABSOLUTE" protect="0"/>'
           '<hp:pos treatAsChar="1" affectLSpacing="0" flowWithText="1" allowOverlap="0" holdAnchorAndSO="0" '
           'vertRelTo="PARA" horzRelTo="COLUMN" vertAlign="TOP" horzAlign="LEFT" vertOffset="0" horzOffset="0"/>'
           '<hp:outMargin left="0" right="0" top="0" bottom="0"/><hp:inMargin left="0" right="0" top="0" bottom="0"/>'
           + "".join(rows) + "</hp:tbl>")
    return (f'<hp:p id="{pid}" paraPrIDRef="0" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">'
            f'<hp:run charPrIDRef="0">{tbl}</hp:run>{_LINESEG.format(w=42520)}</hp:p>')


@pytest.fixture(scope="session")
def sample_hwpx(tmp_path_factory):
    """문단 2개 + 3x3 표 하나인 hwpx. 외부 hwpx 스킬의 build_hwpx.py(minutes 틀)로 만든다.
    (create_document.py는 이 .venv에 python-hwpx가 없어 못 쓴다.)"""
    d = tmp_path_factory.mktemp("sample_hwpx")
    base = BASE_SECTION.read_text(encoding="utf-8")
    head, rest = base.split("<hp:p ", 1)
    first = "<hp:p " + rest.rsplit("</hs:sec>", 1)[0].strip()
    assert first.count("<hp:t/>") == 1
    first = first.replace("<hp:t/>", f"<hp:t>{MAIN_BODY_TEXT}</hp:t>")
    section = d / "section0.xml"
    section.write_text(
        head + first + _para(3000000002, SECOND_BODY_TEXT) + _table_para(3000000003) + "</hs:sec>",
        encoding="utf-8")
    out = d / "sample.hwpx"
    subprocess.run(
        [str(VENV_PYTHON), "-X", "utf8", str(BUILD_HWPX), "--template", "minutes",
         "--section", str(section), "--output", str(out)],
        check=True, capture_output=True, stdin=subprocess.DEVNULL,
    )
    return out


@pytest.fixture(scope="session")
def sample_pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("sample_pdf") / "sample.pdf"
    doc = pymupdf.open()
    doc.new_page(width=595, height=842).insert_text((72, 100), "첫 쪽 첫 줄입니다.", fontname="korea", fontsize=12)
    doc[0].insert_text((72, 130), "첫 쪽 둘째 줄입니다.", fontname="korea", fontsize=12)
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 80), "둘째 쪽 표 시험", fontname="korea", fontsize=12)
    x0, y0, cw, ch = 72, 120, 120, 40
    # 선 굵기가 0.5pt를 넘으면 pymupdf가 선 양쪽을 따로 읽어 칸이 15개로 잡힌다. 0.5로 둔다.
    for r in range(4):  # 가로선 4개
        page.draw_line((x0, y0 + r * ch), (x0 + 3 * cw, y0 + r * ch), color=(0, 0, 0), width=0.5)
    for c in range(4):  # 세로선 4개
        page.draw_line((x0 + c * cw, y0), (x0 + c * cw, y0 + 3 * ch), color=(0, 0, 0), width=0.5)
    for r in range(3):
        for c in range(3):
            page.insert_text((x0 + c * cw + 10, y0 + r * ch + 25), f"칸{r + 1}{c + 1}", fontname="korea", fontsize=11)
    doc.save(path)
    doc.close()
    return path


@pytest.fixture(scope="session")
def long_pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("long_pdf") / "long.pdf"
    doc = pymupdf.open()
    for i in range(1, 41):
        doc.new_page(width=595, height=842).insert_text((72, 100), f"{i}쪽", fontname="korea", fontsize=12)
    doc.save(path)
    doc.close()
    return path


# ---- 시험 도우미 ----

def write_script(directory: Path, code: str, name: str = "script.py") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(code, encoding="utf-8")
    return path


def make_duplicate_entry_copy(hwpx: Path, directory: Path) -> Path:
    """zip에 같은 이름 항목을 한 번 더 넣은 사본(한글이 손상 파일로 보는 모양)."""
    directory.mkdir(parents=True, exist_ok=True)
    out = directory / ("dup_" + Path(hwpx).name)
    shutil.copyfile(hwpx, out)
    with zipfile.ZipFile(hwpx) as src:
        name = "Contents/section0.xml"
        data = src.read(name)
    with zipfile.ZipFile(out, "a") as z:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # zipfile의 "Duplicate name" 경고
            z.writestr(name, data)
    return out


def edited_copy_of(pdf: Path, page: int, tmp: Path) -> Path:
    """page쪽(1부터 셈)에 글 한 줄을 더한 사본."""
    tmp.mkdir(parents=True, exist_ok=True)
    out = tmp / ("edited_" + Path(pdf).name)
    doc = pymupdf.open(pdf)
    doc[page - 1].insert_text((72, 700), "덧붙인 줄입니다.", fontname="korea", fontsize=12)
    doc.save(out)
    doc.close()
    return out


def broken_image_pdf(path: Path) -> Path:
    """그림 자리가 없는 객체(999 0 R)를 가리키는 PDF. 읽을 때 PyMuPDF가 "MuPDF error: …"를 찍는다."""
    doc = pymupdf.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((20, 100), "그림이 빠진 쪽", fontname="korea", fontsize=12)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4), False)
    pix.clear_with(200)
    page.insert_image(pymupdf.Rect(10, 10, 60, 60), pixmap=pix)
    name = page.get_images()[0][7]
    doc.xref_set_key(page.xref, f"Resources/XObject/{name}", "999 0 R")
    doc.save(path)
    doc.close()
    return path


def tool_names(server) -> set[str]:
    return {t.name for t in asyncio.run(server.list_tools())}


def _edge_path() -> Path | None:
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.is_file():
                return p
    return None


def edge_dump_dom(html: Path, console: list | None = None) -> str:
    """msedge 헤드리스로 html을 열어 자바스크립트가 돈 뒤의 DOM을 돌려준다.
    console에 목록을 주면 그 쪽(file://)의 콘솔 메시지(console.log/error, 잡히지 않은 오류)를 담아 준다.
    Edge에 딸린 확장 기능(chrome-extension://)이 찍는 메시지는 뺀다."""
    edge = _edge_path()
    if edge is None:
        pytest.skip("msedge.exe가 없어요")
    log_args = ["--enable-logging=stderr", "--v=0"] if console is not None else []
    with tempfile.TemporaryDirectory() as profile:
        proc = subprocess.run(
            [str(edge), "--headless=new", "--disable-gpu", "--no-first-run",
             f"--user-data-dir={profile}", "--virtual-time-budget=6000", *log_args,
             "--dump-dom", Path(html).resolve().as_uri()],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=60,
        )
    if console is not None:
        console.extend(line for line in proc.stderr.decode("utf-8", errors="replace").splitlines()
                       if ":CONSOLE" in line and "source: file:" in line)
    return proc.stdout.decode("utf-8", errors="replace")
