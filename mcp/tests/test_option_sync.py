"""감싼 스크립트의 실제 옵션과 MCP가 선언한 옵션(SCRIPT_OPTIONS)이 어긋나지 않는지 본다.

스크립트 안쪽을 고치는 것은 MCP에 바로 반영되지만, 옵션이 생기거나 없어지면 MCP 도구 정의도 고쳐야 한다.
"""

import re
import subprocess

import pytest

from p2s_mcp import paths, tools_docs, tools_hwpx, tools_verify
from conftest import VENV_PYTHON

HELP_FLAGS = {"-h", "--help"}
OPTION_LITERAL = re.compile(r"""["'](-{1,2}[a-zA-Z][\w-]*)["']""")
OPTION_LINE = re.compile(r"^\s+(-\S.*?)(?:\s{2,}|$)")
SECTION = re.compile(r"^(options|optional arguments):\s*$", re.IGNORECASE)


def _declared() -> dict[str, set[str]]:
    merged: dict[str, set[str]] = {}
    for module in (tools_verify, tools_docs, tools_hwpx):
        for rel, options in module.SCRIPT_OPTIONS.items():
            merged.setdefault(rel, set()).update(options)
    return merged


DECLARED = _declared()
BLOCKED: dict[str, set[str]] = tools_hwpx.BLOCKED


def _argparse_groups(script) -> list[set[str]]:
    """`--help`의 options 구역에서 옵션 줄마다 별칭 묶음을 뽑는다."""
    run = subprocess.run(
        [str(VENV_PYTHON), "-X", "utf8", str(script), "--help"],
        cwd=script.parent, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    groups: list[set[str]] = []
    in_section = False
    for line in run.stdout.splitlines():
        if SECTION.match(line):
            in_section = True
            continue
        if in_section and line and not line.startswith(" "):
            in_section = False
        if not in_section:
            continue
        found = OPTION_LINE.match(line)
        if not found:
            continue
        names = {part.split()[0] for part in found.group(1).split(", ") if part.startswith("-")}
        groups.append(names)
    return groups


def _source_groups(script) -> list[set[str]]:
    """argparse를 쓰지 않는 스크립트는 소스의 옵션꼴 문자열마다 따로 한 묶음으로 본다."""
    text = script.read_text(encoding="utf-8")
    return [{name} for name in sorted(set(OPTION_LITERAL.findall(text)))]


def real_option_groups(rel: str) -> list[set[str]]:
    script = paths.script(rel)
    uses_argparse = "argparse" in script.read_text(encoding="utf-8")
    groups = _argparse_groups(script) if uses_argparse else _source_groups(script)
    return [group for group in groups if not group & HELP_FLAGS]


def _label(group: set[str]) -> str:
    return "/".join(sorted(group, key=lambda name: (-len(name), name)))


def _advice(name: str, verb: str, option: str) -> str:
    return f"스크립트 {name}에 옵션 {option}가 {verb}요. MCP 도구 정의도 고치고 /mcp에서 다시 연결해 주세요"


@pytest.mark.parametrize("rel", sorted(DECLARED))
def test_script_options_match(rel):
    name = rel.rsplit("/", 1)[-1]
    groups = real_option_groups(rel)
    all_real = set().union(*groups) if groups else set()
    blocked = BLOCKED.get(rel, set())
    problems = []

    for option in sorted(blocked - all_real):
        problems.append(_advice(name, "없어졌어", option) + " (막아 둔 옵션 목록이 낡았어요)")

    unblocked = [group for group in groups if not group & blocked]
    for group in unblocked:
        if not group & DECLARED[rel]:
            problems.append(_advice(name, "생겼어", _label(group)))

    known = set().union(*unblocked) if unblocked else set()
    for option in sorted(DECLARED[rel] - known):
        problems.append(_advice(name, "없어졌어", option))

    assert not problems, "\n".join(problems)
