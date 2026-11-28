"""스킬·규칙·README·setup 문서가 MCP와 맞는지 본다.

- 문서에 백틱으로 적힌 도구 이름은 서버에 실제로 있어야 한다.
- 스킬 설명서의 명령줄 안내는 지우지 않는다(MCP는 지름길이지 유일한 길이 아니다).
- AGENTS.md의 MCP 절은 짧게 둔다.
- setup.ps1이 MCP 설치·안내·시험과 -RegisterCodex 스위치를 갖추고, 묻는 입력을 쓰지 않는다.
"""

import re
from pathlib import Path

import pytest

from conftest import KIT, tool_names
from p2s_mcp.server import build_server

SKILL_DIR = KIT / ".claude" / "skills"
SKILL_FILES = sorted(SKILL_DIR.glob("p2s-*/SKILL.md"))
DOCS = SKILL_FILES + [KIT / "AGENTS.md", KIT / "README.md"]

# 도구 이름처럼 생겼다(소문자 낱말을 밑줄로 이은 형태).
TOOL_LIKE = re.compile(r"^[a-z]+(_[a-z0-9]+)+$")

# 도구가 아닌데 같은 모양인 이름. 문서에 원래 있던 것이고, 이유를 적어 둔다.
NOT_TOOLS = {
    "visible_cell": "inventory.py 결과의 항목 이름(collaboration-map 스킬)",
    "alpha_composite": "Pillow 이미지 합성 함수(diagram 스킬)",
    "clone_char": "ObjKit 메서드(diagram 스킬)",
    "clone_para": "ObjKit 메서드(diagram 스킬)",
    "module_registered_after": "hwp.py verify 결과의 항목 이름(verify 스킬)",
    "test_option_sync": "시험 이름. 아래에서 시험 파일이 실제로 있는지 따로 본다(README)",
}

# 원래 있던 명령줄 안내 가운데 꼭 남아야 하는 조각. 스킬마다 하나 이상.
COMMAND_FRAGMENTS = {
    "p2s-hwpx-verify": ['"$PY" -X utf8 $V/hwpx_doctor.py', '"$PY" -X utf8 $V/hwp.py verify', "$V/render.py", "$V/check_pdf.py", "$V/textdiff.py"],
    "p2s-updating-yearly-hwp-docs": ["PY=.venv/Scripts/python.exe", "mark_edits.py in.hwpx edits.json out.hwpx", "$V/hwp.py verify out.hwpx"],
    "p2s-hwpx-collaboration-map": ["python <이 스킬 경로>/scripts/inventory.py <원본.hwpx>"],
    "p2s-hwpx-diagram": ["scripts/example_demo.py", "scripts/hwpx_objkit.py"],
}

# MCP를 안내하는 줄이 꼭 있어야 하는 스킬.
MCP_LINE_SKILLS = ["p2s-hwpx-verify", "p2s-updating-yearly-hwp-docs", "p2s-hwpx-diagram",
                   "p2s-hwpx-collaboration-map", "p2s-hangul-report"]


def backticked_tool_like(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    return {t for t in re.findall(r"`([^`\n]+)`", text) if TOOL_LIKE.fullmatch(t)}


@pytest.fixture(scope="module")
def registered() -> set[str]:
    return tool_names(build_server())


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.parent.name if p.name == "SKILL.md" else p.name)
def test_tool_names_in_docs_are_registered(path, registered):
    unknown = backticked_tool_like(path) - registered - set(NOT_TOOLS)
    assert unknown == set(), f"{path.name}에 서버에 없는 도구 이름이 있어요: {sorted(unknown)}"


def test_allow_list_is_not_stale(registered):
    """허용 목록의 이름이 진짜 도구가 되었거나 문서에서 사라졌으면 목록에서 뺀다."""
    used = set().union(*(backticked_tool_like(p) for p in DOCS))
    assert set(NOT_TOOLS) & registered == set(), "도구가 된 이름은 허용 목록에서 빼요"
    assert set(NOT_TOOLS) - used == set(), "문서에 없는 이름은 허용 목록에서 빼요"


def test_five_skills_point_to_mcp_tools(registered):
    for name in MCP_LINE_SKILLS:
        text = (SKILL_DIR / name / "SKILL.md").read_text(encoding="utf-8")
        assert "MCP(`p2s-hangul`)" in text, name
        assert backticked_tool_like(SKILL_DIR / name / "SKILL.md") & registered, name


@pytest.mark.parametrize("name", sorted(COMMAND_FRAGMENTS))
def test_skill_keeps_command_lines(name):
    text = (SKILL_DIR / name / "SKILL.md").read_text(encoding="utf-8")
    for fragment in COMMAND_FRAGMENTS[name]:
        assert fragment in text, f"{name}에서 명령줄 안내가 사라졌어요: {fragment}"


def test_verify_skill_mentions_verify_all_and_preview():
    text = (SKILL_DIR / "p2s-hwpx-verify" / "SKILL.md").read_text(encoding="utf-8")
    assert "verify_all" in text and "preview_open" in text and "붙여" in text


def test_agents_mcp_section_is_short_and_complete():
    text = (KIT / "AGENTS.md").read_text(encoding="utf-8")
    match = re.search(r"^## MCP[^\n]*\n(.*?)(?=^## )", text, re.S | re.M)
    assert match, "AGENTS.md에 MCP 절이 없어요"
    lines = [ln for ln in match.group(1).splitlines() if ln.strip()]
    assert len(lines) <= 10, f"MCP 절이 {len(lines)}줄이에요"
    body = match.group(1)
    for must in ("지름길", "note_improvement", "review_improvements", "due", "되짚"):
        assert must in body, must
    # 스킬 표 다음, 사용자와 일하는 방식 앞에 있다
    assert text.index("## 스킬") < text.index("## MCP") < text.index("## 사용자와 일하는 방식")


def test_readme_covers_mcp():
    text = (KIT / "README.md").read_text(encoding="utf-8")
    for must in ("mcp/", "docs/MCP_*.md", "pip install -e mcp", "-RegisterCodex", "/mcp", "신뢰", "다시 연결",
                 "pytest mcp/tests -q", "test_option_sync"):
        assert must in text, must
    assert (KIT / "mcp" / "tests" / "test_option_sync.py").is_file()


def test_setup_script_covers_mcp():
    text = (KIT / "setup.ps1").read_text(encoding="utf-8-sig")
    assert "-e (Join-Path $Root 'mcp')" in text
    assert "[switch]$RegisterCodex" in text
    assert "pytest mcp/tests -q" in text
    assert "config.toml.bak-" in text or ".bak-$stamp" in text
    assert "Read-Host" not in text
    assert (KIT / "tools" / "mcp_status.py").is_file()


def test_registration_files_match_docs():
    assert (KIT / ".mcp.json").is_file() and (KIT / ".codex" / "config.toml").is_file()
    assert "tool_timeout_sec = 600" in (KIT / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert '"MCP_TOOL_TIMEOUT": "600000"' in (KIT / ".claude" / "settings.json").read_text(encoding="utf-8")
