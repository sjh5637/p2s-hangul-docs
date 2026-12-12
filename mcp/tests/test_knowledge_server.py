"""지식 전달(guide 도구·자료·프롬프트), 서버 안내문, 도구 묶음, 키트 밖 조용히, 켤 때 정리."""

import asyncio
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

from conftest import JOB_NAME, KIT, VENV_PYTHON, broken_image_pdf, tool_names, write_script
from p2s_mcp import (guards, improve, jobs, knowledge, pagefit, paths, server, tools_docs, tools_hwpx, tools_preview,
                     tools_verify)
from p2s_mcp.knowledge import guide, list_topics, read_topic
from p2s_mcp.preview_layout import page_layout
from p2s_mcp.server import build_server, housekeeping, start_housekeeping

PKG = Path(knowledge.__file__).parent
SKILLS = {"p2s-hwpx-verify", "p2s-updating-yearly-hwp-docs", "p2s-hangul-report", "p2s-hwpx-diagram",
          "p2s-hwpx-collaboration-map", "hwpx"}
FRONT = "---\nname: p2s-x\ndescription: 시험용 스킬이에요\n---\n"

# 지금 도구는 40개다(보완 도구 둘 포함. 인계 도구 read_handoff는 P2S 스킬 담당이라 뺐다).
EXPECTED_MIN_TOOLS = 40
# 안내문에 먼저 적어 둔, 아직 없는 도구(Task 12가 단다). 도구가 생기면 여기서 뺀다.
FORTHCOMING_TOOLS: set[str] = set()

HOUR = 3600
DAY = 24 * HOUR


def make_fake_skill(tmp_path: Path, name: str, body: str) -> SimpleNamespace:
    """tmp_path/kit 아래에 스킬 하나와 AGENTS.md만 있는 가짜 키트."""
    root = tmp_path / "kit"
    folder = root / ".claude" / "skills" / name
    folder.mkdir(parents=True)
    skill_md = folder / "SKILL.md"
    skill_md.write_text(FRONT + body, encoding="utf-8")
    (root / "AGENTS.md").write_text("# 가짜 규칙\n", encoding="utf-8")
    return SimpleNamespace(root=root, folder=folder, skill_md=skill_md)


def resource_uris(s) -> set[str]:
    return {str(r.uri) for r in asyncio.run(s.list_resources())}


def read_resource(s, uri: str) -> str:
    return "".join(c.content for c in asyncio.run(s.read_resource(uri)))


def prompt_names(s) -> set[str]:
    return {p.name for p in asyncio.run(s.list_prompts())}


def prompt_text(s, name: str, arguments: dict | None = None) -> str:
    result = asyncio.run(s.get_prompt(name, arguments))
    return "".join(m.content.text for m in result.messages)


def _age(path: Path, seconds: float) -> None:
    t = time.time() - seconds
    os.utime(path, (t, t))


# ---- 주제와 읽기 ----

def test_topics_cover_all_skills():
    names = {t["name"] for t in list_topics()}
    assert SKILLS | {"rules"} <= names
    assert "handoff-template" not in names  # 인계 틀은 P2S 스킬 담당이라 주제에서 뺐다


def test_foreign_skill_folder_is_not_a_topic(tmp_path, monkeypatch):
    # 허용 목록 밖의 스킬 폴더(예: 따로 설치한 P2S)는 주제 목록에도, 읽기에도 나오지 않는다
    fake = make_fake_skill(tmp_path, "p2s-coordinator", "남의 스킬")
    monkeypatch.setenv("P2S_KIT_ROOT", str(fake.root))
    assert "p2s-coordinator" not in {t["name"] for t in list_topics()}
    with pytest.raises(FileNotFoundError):
        read_topic("p2s-coordinator")


def test_topic_files_and_descriptions():
    topics = {t["name"]: t for t in list_topics()}
    for name in SKILLS:
        assert topics[name]["files"][0] == "SKILL.md"
        assert topics[name]["description"]
    report = topics["p2s-hangul-report"]["files"]
    assert {"검토기준.md", "시작_프롬프트.md"} <= set(report)
    assert "references/hwpx-format.md" in topics["hwpx"]["files"]
    assert topics["hwpx"]["description"].startswith("한글 HWPX")  # 따옴표를 벗겼다
    assert "base" in topics["hwpx"]["templates"]
    assert topics["p2s-updating-yearly-hwp-docs"]["examples"] == [
        "example-gasanjeom/build.py", "example-gasanjeom/content.py"]
    assert topics["p2s-hwpx-diagram"]["examples"] == ["scripts/example_demo.py"]
    assert topics["rules"]["files"] == ["AGENTS.md"]


def test_read_topic_is_live(tmp_path, monkeypatch):     # 복사본이 아니라 제자리 파일
    fake = make_fake_skill(tmp_path, "p2s-hwpx-verify", "처음")  # 허용 목록의 이름이어야 주제가 된다
    monkeypatch.setenv("P2S_KIT_ROOT", str(fake.root))
    assert "처음" in read_topic("p2s-hwpx-verify")
    fake.skill_md.write_text(FRONT + "바뀜", encoding="utf-8")
    assert "바뀜" in read_topic("p2s-hwpx-verify")


def test_read_topic_reads_attached_docs_and_examples():
    assert "한글 문서 검증" in read_topic("p2s-hwpx-verify")
    assert read_topic("p2s-hangul-report", "검토기준.md").strip()
    assert read_topic("hwpx", "references/hwpx-format.md").strip()
    assert read_topic("hwpx", "references\\hwpx-format.md").strip()  # 역슬래시도 받는다
    assert "def " in read_topic("p2s-updating-yearly-hwp-docs", "example-gasanjeom/build.py")
    assert "def " in read_topic("p2s-hwpx-diagram", "scripts/example_demo.py")
    assert "업무용 한글 문서작업 폴더" in read_topic("rules")


def test_read_topic_rejects_escape():
    with pytest.raises(FileNotFoundError):
        read_topic("p2s-hwpx-verify", "../../../AGENTS.md")


@pytest.mark.parametrize("bad", [
    "..\\..\\..\\AGENTS.md",
    "references/../SKILL.md",
    ".. /SKILL.md",
    str(KIT / "AGENTS.md"),
    "C:AGENTS.md",
    "/AGENTS.md",
    "scripts/hwp.py",        # .md도 예제도 아니다
    "없는문서.md",
    "SKILL\x00.md",
])
def test_read_topic_rejects_outside_and_unlisted(bad):
    with pytest.raises(FileNotFoundError) as e:
        read_topic("p2s-hwpx-verify", bad)
    assert "SKILL.md" in str(e.value)  # 읽을 수 있는 파일 목록을 알려 준다


def test_read_topic_unknown_lists_topics():
    with pytest.raises(FileNotFoundError) as e:
        read_topic("없는-주제")
    assert "p2s-hwpx-verify" in str(e.value) and "rules" in str(e.value)
    with pytest.raises(FileNotFoundError):
        read_topic("../p2s-hwpx-verify")


def test_guide_tool(kit_tmp):
    listed = guide()
    assert listed["ok"] and SKILLS <= {t["name"] for t in listed["topics"]}
    one = guide("p2s-hwpx-verify")
    assert one["ok"] and "한글 문서 검증" in one["text"] and one["file"] == "SKILL.md"
    ref = guide("hwpx", "references/hwpx-format.md")
    assert ref["ok"] and ref["file"] == "references/hwpx-format.md"
    missing = guide("없는-주제")
    assert missing["ok"] is False and "p2s-hwpx-verify" in missing["summary"]
    escape = guide("p2s-hwpx-verify", "../../../AGENTS.md")
    assert escape["ok"] is False
    no_topic = guide(None, "SKILL.md")
    assert no_topic["ok"] is False


# ---- 안내문 ----

def test_instructions_length_and_fallback_rule():
    text = (PKG / "instructions.md").read_text(encoding="utf-8")
    assert len(text) <= 2200 and "직접 스크립트" in text and "note_improvement" in text


def test_instructions_name_only_real_tools_and_topics():
    """안내문의 `이름`은 core 묶음에 있는 도구, 주제 이름, 곧 생길 도구(FORTHCOMING_TOOLS) 중 하나다."""
    text = (PKG / "instructions.md").read_text(encoding="utf-8")
    names = {t for t in re.findall(r"`([^`]+)`", text) if re.fullmatch(r"[a-z][a-z0-9_-]*", t)}
    allowed = tool_names(build_server(env={"P2S_MCP_TOOLS": "core"})) | {t["name"] for t in list_topics()}
    assert names, "안내문에 도구·주제 이름이 하나도 없어요"
    assert names - allowed - FORTHCOMING_TOOLS == set()
    assert {"guide", "verify_all", "job_files"} <= names
    assert SKILLS <= names  # 스킬 지도에 일곱 스킬이 다 있다


def test_server_has_instructions():
    text = (PKG / "instructions.md").read_text(encoding="utf-8")
    assert build_server().instructions == text


# ---- 묶음 ----

def test_every_tool_module_has_group():
    assert {m.GROUP for m in (jobs, tools_verify, tools_preview, knowledge, improve)} == {"core"}
    assert {m.GROUP for m in (tools_docs, tools_hwpx)} == {"extra"}


def test_core_group_hides_extra():
    names = tool_names(build_server(env={"P2S_MCP_TOOLS": "core"}))
    assert "verify_all" in names and "hwpx_edit" not in names
    assert {"guide", "job_files", "preview_open"} <= names and "mark_edits" not in names


def test_unknown_group_means_all():
    assert "hwpx_edit" in tool_names(build_server(env={"P2S_MCP_TOOLS": "검증만"}))
    assert "hwpx_edit" in tool_names(build_server(env={"P2S_MCP_TOOLS": "all"}))


def test_all_tools_registered():
    assert len(tool_names(build_server())) >= EXPECTED_MIN_TOOLS


# ---- 서버 stdout은 MCP 통로뿐 ----

def test_pymupdf_messages_go_to_stderr_after_server_setup(capfd, monkeypatch, tmp_path, sample_hwpx):
    """PyMuPDF는 고장 난 PDF를 읽으며 "MuPDF error: …"를 기본으로 sys.stdout에 찍는다. 서버가 프로세스 안에서
    PDF를 읽으므로(쪽수, 남은 공간, 미리보기) 서버를 만든 뒤에는 stderr로 가야 한다."""
    monkeypatch.setattr(pymupdf, "_g_out_message", sys.stdout)  # 서버를 켤 때의 기본값(그때의 sys.stdout)
    build_server()
    pdf = broken_image_pdf(tmp_path / "그림 빠짐.pdf")
    tools_verify._page_count(pdf)
    pagefit.room_by_page(pdf, sample_hwpx)
    with pymupdf.open(pdf) as doc:
        page_layout(doc[0])
    out, err = capfd.readouterr()
    assert out == "" and "MuPDF error" in err


READ_BROKEN_PDF = """import sys
from p2s_mcp import pagefit, server
server.build_server()
print(pagefit.room_by_page(sys.argv[1], sys.argv[2]), file=sys.stderr)
"""


def test_server_process_stdout_stays_empty_on_broken_pdf(tmp_path, sample_hwpx):
    """서버처럼 build_server()를 부른 프로세스가 고장 난 PDF를 읽어도 stdout에는 아무것도 나오지 않는다."""
    pdf = broken_image_pdf(tmp_path / "그림 빠짐.pdf")
    script = write_script(tmp_path / "스크립트", READ_BROKEN_PDF, "read_broken.py")
    run = subprocess.run([str(VENV_PYTHON), "-X", "utf8", str(script), str(pdf), str(sample_hwpx)],
                         cwd=tmp_path, capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
    assert run.returncode == 0, run.stderr.decode("utf-8", errors="replace")
    assert run.stdout == b"" and b"MuPDF error" in run.stderr


# ---- 키트 밖 조용히 ----

def test_quiet_outside_kit(tmp_path, housekeeping_calls):
    s = build_server(cwd=tmp_path, env={"P2S_MCP_REQUIRE_KIT_CWD": "1"})
    assert tool_names(s) == set() and not s.instructions
    assert resource_uris(s) == set() and prompt_names(s) == set()
    assert housekeeping_calls == []


@pytest.mark.parametrize("where", ["top", "sub", "upper"])
def test_require_kit_cwd_inside_kit_is_normal(where, housekeeping_calls):
    cwd = {"top": KIT, "sub": KIT / "docs", "upper": Path(str(KIT).upper() + os.sep)}[where]
    s = build_server(cwd=cwd, env={"P2S_MCP_REQUIRE_KIT_CWD": "1"})
    assert "verify_all" in tool_names(s) and s.instructions
    assert housekeeping_calls == [1]


def test_outside_kit_without_require_registers_all(tmp_path, housekeeping_calls):
    s = build_server(cwd=tmp_path, env={})
    assert "hwpx_edit" in tool_names(s) and s.instructions
    assert housekeeping_calls == []  # 정리는 키트 안에서 켰을 때만


# ---- 자료 ----

def test_resources_cover_skills_rules_examples_templates():
    s = build_server()
    uris = resource_uris(s)
    assert {"p2s://rules", "p2s://hwpx-templates",
            "p2s://examples/example-gasanjeom/build.py", "p2s://examples/example-gasanjeom/content.py",
            "p2s://examples/example_demo.py",
            "p2s://skills/hwpx/references/hwpx-format.md"} <= uris
    for name in SKILLS:
        assert f"p2s://skills/{name}/SKILL.md" in uris
    korean = [r for r in asyncio.run(s.list_resources()) if r.name == "p2s-hangul-report/검토기준.md"]
    assert len(korean) == 1  # 이름에는 한글 파일 이름이 그대로 보인다
    assert read_resource(s, str(korean[0].uri)) == read_topic("p2s-hangul-report", "검토기준.md")
    assert "업무용 한글 문서작업 폴더" in read_resource(s, "p2s://rules")
    assert "def " in read_resource(s, "p2s://examples/example_demo.py")
    templates = read_resource(s, "p2s://hwpx-templates").splitlines()
    assert {"base", "gonmun", "minutes", "proposal", "report"} <= set(templates)


def test_resources_read_live(tmp_path, monkeypatch):
    fake = make_fake_skill(tmp_path, "p2s-hwpx-verify", "처음")  # 허용 목록의 이름이어야 주제가 된다
    monkeypatch.setenv("P2S_KIT_ROOT", str(fake.root))
    s = build_server()
    assert {"p2s://skills/p2s-hwpx-verify/SKILL.md", "p2s://rules"} <= resource_uris(s)
    assert "처음" in read_resource(s, "p2s://skills/p2s-hwpx-verify/SKILL.md")
    fake.skill_md.write_text(FRONT + "바뀜", encoding="utf-8")
    (fake.root / "AGENTS.md").write_text("# 바뀐 규칙\n", encoding="utf-8")
    assert "바뀜" in read_resource(s, "p2s://skills/p2s-hwpx-verify/SKILL.md")
    assert "바뀐 규칙" in read_resource(s, "p2s://rules")


# ---- 프롬프트 ----

def test_prompts_one_per_skill_with_job(kit_tmp):
    s = build_server()
    assert SKILLS <= prompt_names(s)
    meta = {p.name: p for p in asyncio.run(s.list_prompts())}["p2s-hwpx-verify"]
    assert [(a.name, a.required) for a in meta.arguments] == [("job", False)]
    plain = prompt_text(s, "p2s-hwpx-verify")
    assert plain == read_topic("p2s-hwpx-verify") and "지금 작업" not in plain
    with_job = prompt_text(s, "p2s-hwpx-verify", {"job": "1"})
    assert with_job.startswith(plain.rstrip("\n"))
    assert with_job.rstrip().endswith(f"지금 작업: 작업/{JOB_NAME}/")
    unknown = prompt_text(s, "hwpx", {"job": "77_없는작업"})
    assert unknown.rstrip().endswith("지금 작업: 작업/77_없는작업/")


# ---- 켤 때 정리 ----

def test_housekeeping_removes_only_old_mcp_leftovers(kit_tmp, capsys):
    mcp = paths.mcp_dir()
    made = {}

    def put(rel: str, age: float, text: str = "x") -> Path:
        p = mcp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        _age(p, age)
        made[rel] = p
        return p

    put("tmp/old.json", 25 * HOUR)
    put("tmp/new.json", 1 * HOUR)
    put("tmp/olddir/a.txt", 30 * HOUR)
    _age(mcp / "tmp" / "olddir", 30 * HOUR)
    put("tmp/mixdir/old.txt", 30 * HOUR)
    put("tmp/mixdir/new.txt", 1 * HOUR)
    _age(mcp / "tmp" / "mixdir", 30 * HOUR)
    put("policy/old.json", 25 * HOUR)
    put("policy/new.json", 2 * HOUR)
    put("out/old.txt", 8 * DAY)
    put("out/recent.txt", 3 * DAY)
    put("out/old.log", 8 * DAY)        # .txt가 아니다
    put("usage.jsonl", 30 * DAY)       # MCP 파일이지만 정리 대상이 아니다
    put("open/01_v1.hwpx", 30 * DAY)   # 사용자에게 열어 준 사본
    job_file = kit_tmp.job / "결과" / "옛날.hwpx"
    job_file.write_bytes(b"job")
    _age(job_file, 30 * DAY)

    housekeeping()

    gone = {"tmp/old.json", "tmp/olddir/a.txt", "policy/old.json", "out/old.txt"}
    for rel, p in made.items():
        assert p.exists() == (rel not in gone), rel
    assert not (mcp / "tmp" / "olddir").exists()
    assert job_file.is_file()
    cache = guards._load_cache()
    assert any(k.endswith("옛날.hwpx") for k in cache)  # 해시 캐시를 데웠다
    assert capsys.readouterr().out == ""


def test_housekeeping_swallows_errors(kit_tmp, monkeypatch):
    old = paths.mcp_dir() / "tmp" / "old.json"
    old.parent.mkdir(parents=True)
    old.write_text("x", encoding="utf-8")
    _age(old, 25 * HOUR)

    def boom(*_a, **_k):
        raise RuntimeError("시험용 오류")

    monkeypatch.setattr(guards.Snapshot, "take", classmethod(boom))
    housekeeping()  # 해시 캐시가 실패해도 정리는 한다
    assert not old.exists()
    monkeypatch.setattr(paths, "mcp_dir", boom)
    housekeeping()  # 아무것도 못 해도 오류를 올리지 않는다


def test_start_housekeeping_does_not_block(monkeypatch):
    release, started = threading.Event(), threading.Event()

    def slow():
        started.set()
        release.wait(30)

    monkeypatch.setattr(server, "housekeeping", slow)
    t = start_housekeeping()
    try:
        assert t.daemon
        assert started.wait(10)
        assert t.is_alive()  # 정리가 끝나지 않았는데도 돌아왔다
    finally:
        release.set()
        t.join(10)


def test_build_server_starts_housekeeping_inside_kit(housekeeping_calls):
    build_server(cwd=KIT, env={})
    assert housekeeping_calls == [1]
