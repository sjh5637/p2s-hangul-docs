"""키트 지식을 MCP로 내준다: 안내 도구(guide), 자료(resource), 스킬별 프롬프트, 서버 안내문. 묶음 core.

스킬 파일은 복사하지 않는다. 읽을 때마다 .claude/skills/와 키트 맨 위 AGENTS.md를 그 자리에서 읽으므로
스킬을 고치면 다음 호출부터 바로 반영된다. 자료 목록은 서버를 켤 때 한 번 만든다(새로 생긴 파일은 다시
연결해야 목록에 보인다. guide 도구로는 바로 보인다).

읽을 수 있는 것은 주제 목록(list_topics)에 적힌 파일뿐이다: 스킬마다 SKILL.md, 스킬 폴더 맨 위의 다른 .md,
references/*.md, 그리고 EXAMPLES의 예제 스크립트. 주제 폴더 밖을 가리키는 경로는 받지 않는다.
"""

import inspect
import re
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.prompts import Prompt
from mcp.server.fastmcp.resources import FunctionResource
from pydantic import AnyUrl, Field

from . import paths
from .jobs import resolve_job, coordinator_enabled
from .results import logged

GROUP = "core"

SKILL_MD = "SKILL.md"
RULES = "rules"
# 스킬이 아닌 주제: 이름 → (키트 맨 위 파일, 설명)
KIT_TOPICS = {
    RULES: ("AGENTS.md", "이 키트의 작업 규칙 원문(AGENTS.md)이에요. 보기·고치기 구분, 원본 보호, 사실과 내용, 문체, 한글 파일 다루기"),
}
# 예제 스크립트: 자료 이름(p2s://examples/<이름>) → (스킬, 스킬 폴더 기준 경로)
EXAMPLES = {
    "example-gasanjeom/build.py": ("p2s-hangul-update-yearly", "example-gasanjeom/build.py"),
    "example-gasanjeom/content.py": ("p2s-hangul-update-yearly", "example-gasanjeom/content.py"),
    "example_demo.py": ("p2s-hangul-diagram", "scripts/example_demo.py"),
}
HWPX_SKILL = "hwpx"
INSTRUCTIONS = Path(__file__).with_name("instructions.md")
JOB_HELP = "작업 번호나 작업 폴더 이름(예: 1, 01, 01_계획서). 주면 지금 작업 폴더를 한 줄 덧붙여요"
NO_TEMPLATES = "양식 틀 폴더(hwpx/templates)가 없어요. setup.ps1을 실행했는지 확인해 주세요"
_MIME = {".md": "text/markdown", ".py": "text/x-python"}


def instructions() -> str:
    """서버 안내문(연결할 때 클라이언트에 주는 글)."""
    text = INSTRUCTIONS.read_text(encoding="utf-8")
    if coordinator_enabled():
        text += "\n이 프로젝트의 협업 스킬은 p2s-agent-coordinator MCP를 우선한다. resume_job으로 재개하고 coordinate_files로 점유를 확인하며 save_handoff로 인계한다.\n"
    return text


# ---- 주제 ----

def _description(text: str) -> str:
    """SKILL.md 머리(--- 사이)의 description 한 줄. 감싼 따옴표는 벗긴다."""
    text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    if end < 0:
        return ""
    for line in text[3:end].splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == "description":
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value
    return ""


def _skill_dirs() -> list[Path]:
    try:
        return sorted(d for d in paths.skills_dir().iterdir() if (d / SKILL_MD).is_file()
                      and d.name.casefold() != "p2s-continue-work-in-other-agent"
                      and (not d.name.casefold().startswith("p2s-agent-coordinator-") or coordinator_enabled())
                      and (d.name.casefold() != "p2s-job-handoff"
                           or (d.name == "p2s-job-handoff" and coordinator_enabled())))
    except OSError:
        return []


def _md_files(folder: Path) -> list[str]:
    """SKILL.md, 폴더 맨 위의 다른 .md, references/*.md 순서."""
    if folder.name == "p2s-job-handoff" or folder.name.startswith("p2s-agent-coordinator-"):
        return [SKILL_MD]
    files = [SKILL_MD]
    try:
        files += sorted(p.name for p in folder.iterdir()
                        if p.is_file() and p.suffix.lower() == ".md" and p.name.lower() != SKILL_MD.lower())
    except OSError:
        pass
    refs = folder / "references"
    try:
        files += sorted(f"references/{p.name}" for p in refs.iterdir() if p.is_file() and p.suffix.lower() == ".md")
    except OSError:
        pass
    return files


def hwpx_templates() -> list[str]:
    """hwpx 스킬 양식 틀 폴더 이름(base, gonmun 등). 폴더가 없으면 빈 목록."""
    try:
        return sorted(p.name for p in (paths.skills_dir() / HWPX_SKILL / "templates").iterdir() if p.is_dir())
    except OSError:
        return []


def list_topics() -> list[dict]:
    """주제 목록. 스킬마다 {name, description, files}(+ 예제가 있으면 examples, hwpx는 templates),
    그 뒤에 rules(AGENTS.md)."""
    topics = []
    for folder in _skill_dirs():
        try:
            text = (folder / SKILL_MD).read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        topic = {"name": folder.name, "description": _description(text), "files": _md_files(folder)}
        examples = [rel for skill, rel in EXAMPLES.values() if skill == folder.name and (folder / rel).is_file()]
        if examples:
            topic["examples"] = examples
        if folder.name == HWPX_SKILL:
            topic["templates"] = hwpx_templates()
        topics.append(topic)
    for name, (file, description) in KIT_TOPICS.items():
        topics.append({"name": name, "description": description, "files": [file]})
    return topics


def _clean_rel(file: str) -> str | None:
    """주제 폴더 기준 상대 경로를 / 로 맞춘다. 절대 경로, 드라이브 문자, 제어 문자, 점으로만 된 조각(..)이 있으면 None."""
    text = str(file).strip().replace("\\", "/")
    if not text or text.startswith("/") or re.match(r"^[A-Za-z]:", text) or any(ord(ch) < 32 for ch in text):
        return None
    parts = text.split("/")
    if any(not p.strip(" .") for p in parts):  # 빈 조각, ".", "..", ".. "(윈도우는 끝 공백·점을 지운다)
        return None
    return "/".join(parts)


def _locate(name: str, file: str | None) -> tuple[str, str, Path]:
    """(주제 이름, 주제 안 파일, 실제 경로). 없는 주제·파일, 주제 밖 경로는 목록을 담은 FileNotFoundError."""
    topics = {t["name"]: t for t in list_topics()}
    key = str(name or "").strip()
    topic = topics.get(key)
    if topic is None:
        raise FileNotFoundError(f"'{name}' 주제를 찾지 못했어요. 주제: {', '.join(topics)}")
    readable = topic["files"] + topic.get("examples", [])
    asked = file is not None and str(file).strip() != ""
    wanted = _clean_rel(file) if asked else readable[0]
    base = paths.kit_root() if key in KIT_TOPICS else paths.skills_dir() / key
    rel = paths.relative_parts(base / wanted, base) if wanted else None
    if rel:
        for f in readable:  # 대소문자·유니코드 정규화가 달라도 같은 파일이면 받는다
            if paths.relative_parts(base / f, base) == rel and (base / f).is_file():
                return key, f, base / f
    shown = file if asked else readable[0]
    raise FileNotFoundError(f"'{shown}' 파일은 {key} 주제에 없어요. 읽을 수 있는 파일: {', '.join(readable)}")


def read_topic(name: str, file: str | None = None) -> str:
    """주제의 파일을 그 자리에서 읽는다. file을 주지 않으면 SKILL.md(규칙 주제는 그 파일)."""
    return _locate(name, file)[2].read_text(encoding="utf-8", errors="replace")


@logged("guide")
def guide(
    topic: Annotated[str | None, Field(
        description="주제 이름(스킬 이름, rules). 비우면 주제 목록을 보여 줘요")] = None,
    file: Annotated[str | None, Field(
        description="주제 안의 문서(예: references/hwpx-format.md, 검토기준.md). 비우면 SKILL.md")] = None,
) -> dict:
    """키트의 스킬 설명서와 작업 규칙을 그 자리에서 읽어 줘요. topic 없이 부르면 주제 목록과 언제 쓰는지(각 스킬 설명)를 보여 주고, topic에 스킬 이름을 주면 그 SKILL.md를, file도 주면 딸린 문서나 예제 스크립트를 돌려줘요. 일을 시작하기 전에 맞는 스킬을 먼저 읽어 주세요."""
    if topic is None or not str(topic).strip():
        if file is not None and str(file).strip():
            raise ValueError("file을 주려면 topic(주제 이름)도 함께 주세요")
        from . import __version__
        topics = list_topics()
        return {"ok": True, "version": __version__, "summary": f"주제가 {len(topics)}개 있어요. topic에 이름을 주면 그 내용을 돌려줘요",
                "topics": topics}
    key, rel, path = _locate(topic, file)
    return {"ok": True, "summary": f"{key} 주제의 {rel} 내용이에요", "topic": key, "file": rel,
            "text": path.read_text(encoding="utf-8", errors="replace")}


# ---- 자료와 프롬프트 ----

def _reader(name: str, file: str):
    def read() -> str:
        return read_topic(name, file)
    return read


def _templates_text() -> str:
    return "\n".join(hwpx_templates()) or NO_TEMPLATES


def _resource(uri: str, name: str, description: str, file: str, fn) -> FunctionResource:
    mime = _MIME.get(Path(file).suffix.lower(), "text/plain")
    return FunctionResource(uri=AnyUrl(uri), name=name, description=description, mime_type=mime, fn=fn)


def _register_resources(mcp: FastMCP) -> None:
    """있는 파일마다 자료 하나. 주소의 한글·공백은 %로 바꾸고(주소 규칙), 이름에는 그대로 보인다."""
    for topic in list_topics():
        name = topic["name"]
        if name in KIT_TOPICS:
            file = topic["files"][0]
            if (paths.kit_root() / file).is_file():
                mcp.add_resource(_resource(f"p2s://{name}", name, topic["description"], file, _reader(name, file)))
            continue
        for file in topic["files"]:
            if (paths.skills_dir() / name / file).is_file():
                mcp.add_resource(_resource(f"p2s://skills/{quote(name)}/{quote(file)}", f"{name}/{file}",
                                           f"{name} 스킬의 {file}", file, _reader(name, file)))
    for example, (skill, rel) in EXAMPLES.items():
        if (paths.skills_dir() / skill / rel).is_file():
            mcp.add_resource(_resource(f"p2s://examples/{quote(example)}", f"examples/{example}",
                                       f"{skill} 스킬의 예제 스크립트({rel})", rel, _reader(skill, rel)))
    mcp.add_resource(FunctionResource(
        uri=AnyUrl("p2s://hwpx-templates"), name="hwpx-templates", mime_type="text/plain", fn=_templates_text,
        description="hwpx 스킬의 양식 틀(templates/) 이름 목록이에요. 한 줄에 하나씩"))


def skill_prompt(skill: str, job: str | None = None) -> str:
    """그 스킬의 SKILL.md. job을 주면 맨 끝에 "지금 작업: 작업/<작업 폴더>/" 한 줄을 붙인다."""
    text = read_topic(skill)
    if job is None or not str(job).strip():
        return text
    try:
        folder = resolve_job(job).name
    except FileNotFoundError:
        folder = str(job).strip()
    body = text.rstrip("\n")
    return f"{body}\n\n지금 작업: 작업/{folder}/\n"


def _prompt_fn(skill: str):
    def prompt(job: Annotated[str | None, Field(description=JOB_HELP)] = None) -> str:
        return skill_prompt(skill, job)
    return prompt


def _register_prompts(mcp: FastMCP) -> None:
    for topic in list_topics():
        if topic["name"] not in KIT_TOPICS:
            mcp.add_prompt(Prompt.from_function(_prompt_fn(topic["name"]), name=topic["name"],
                                                description=topic["description"]))


def register(mcp: FastMCP) -> None:
    """안내 도구, 자료, 스킬별 프롬프트를 단다(묶음 core)."""
    mcp.add_tool(guide, description=inspect.cleandoc(guide.__doc__))
    _register_resources(mcp)
    _register_prompts(mcp)
