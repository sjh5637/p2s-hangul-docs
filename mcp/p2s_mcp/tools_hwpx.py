"""외부 hwpx 스킬(Canine89/hwpxskill)의 스크립트 14개를 도구로 감싼다. 묶음 extra.

스크립트는 저장소에 없고 setup이 내려받는다. 도구마다 쓰는 옵션은 매개변수로 두고, 그 밖의 옵션은
extra_args로 받되 ALLOWED에 든 것만 통과시킨다. 사용자의 한글에 붙거나 닫는 옵션(BLOCKED)은 막는다.
파일을 쓰는 옵션의 값은 모두 check_output(원본/ 금지, 덮어쓰기 금지)을 거친다.
"""

import inspect
from pathlib import Path
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from . import guards, paths
from .guards import GuardError
from .results import logged
from .toolkit import finish, input_path, output_path, resolve_path, run_kit

GROUP = "extra"

_SCRIPTS = "hwpx/scripts"
ANALYZE = f"{_SCRIPTS}/analyze_template.py"
SLOTS = f"{_SCRIPTS}/hwpx_slots.py"
EDIT = f"{_SCRIPTS}/edit_hwpx.py"
CREATE = f"{_SCRIPTS}/create_document.py"
BUILD = f"{_SCRIPTS}/build_hwpx.py"
VALIDATE = f"{_SCRIPTS}/validate.py"
TEXT = f"{_SCRIPTS}/text_extract.py"
PAGE_GUARD = f"{_SCRIPTS}/page_guard.py"
CONTENT_GUARD = f"{_SCRIPTS}/content_guard.py"
FINALIZE = f"{_SCRIPTS}/finalize_hwpx.py"
FIX_NS = f"{_SCRIPTS}/fix_namespaces.py"
GONMUN = f"{_SCRIPTS}/gonmun_lint.py"
PACK = f"{_SCRIPTS}/office/pack.py"
UNPACK = f"{_SCRIPTS}/office/unpack.py"

# 스크립트마다 실제 옵션: (긴 이름, 짧은 이름, 종류). 종류: f 플래그, v 값, w 파일을 쓰는 경로 값.
# 스크립트 옵션이 바뀌면 Task 13의 동기화 시험이 알려 준다.
_SPECS: dict[str, list[tuple[str, str | None, str]]] = {
    ANALYZE: [("--extract-header", None, "w"), ("--extract-section", None, "w")],
    SLOTS: [("--output", "-o", "w"), ("--preview-len", None, "v"), ("--no-empty-cells", None, "f"),
            ("--pretty", None, "f")],
    EDIT: [("--output", "-o", "w"), ("--replace", None, "v"), ("--replace-json", None, "v"),
           ("--cell", None, "v"), ("--paragraph", None, "v"), ("--paragraph-json", None, "v"),
           ("--slot", None, "v"), ("--slot-json", None, "v"), ("--max-hangul-run", None, "v"),
           ("--allow-over-budget", None, "f")],
    CREATE: [("--input", "-i", "v"), ("--output", "-o", "w"), ("--format", "-f", "v")],
    BUILD: [("--template", "-t", "v"), ("--header", None, "v"), ("--section", None, "v"),
            ("--title", None, "v"), ("--creator", None, "v"), ("--output", "-o", "w")],
    VALIDATE: [("--layout", None, "f")],
    TEXT: [("--format", "-f", "v"), ("--include-tables", None, "f"), ("--output", "-o", "w")],
    # page_guard의 --output은 검사할 결과 파일이다(읽기)
    PAGE_GUARD: [("--reference", "-r", "v"), ("--output", "-o", "v"), ("--max-text-delta-ratio", None, "v"),
                 ("--max-paragraph-delta-ratio", None, "v"), ("--json", None, "f"),
                 ("--write-budget", None, "w"), ("--budget-profile", None, "v"),
                 ("--write-structure", None, "w"), ("--structure-profile", None, "v"),
                 ("--no-strict-paragraph-budget", None, "f"), ("--skip-text-drift", None, "f"),
                 ("--allow-empty-fill", None, "f"), ("--max-empty-fill-chars", None, "v")],
    CONTENT_GUARD: [("--reference", None, "v"), ("--max-unchanged-ratio", None, "v"), ("--rules", None, "v"),
                    ("--forbid", None, "v"), ("--forbid-regex", None, "v"), ("--require", None, "v"),
                    ("--require-regex", None, "v"), ("--placeholder-regex", None, "v"),
                    ("--no-default-placeholders", None, "f"), ("--json", None, "f")],
    FINALIZE: [("--output", "-o", "w"), ("--strip-linesegarray", None, "f"), ("--layout", None, "f"),
               ("--hancom", None, "f"), ("--visible", None, "f"), ("--json", None, "w")],
    FIX_NS: [("--output", "-o", "w")],
    GONMUN: [("--hwpx", None, "v"), ("--file", None, "v"), ("--format", None, "v")],
    PACK: [],
    UNPACK: [("--pretty", None, "f")],
}

# 막는 옵션: 사용자의 한글을 열고 닫거나 화면에 띄운다
BLOCKED: dict[str, set[str]] = {FINALIZE: {"--hancom", "--visible"}}

# 도구가 스스로 지키는 쓰기 규칙: 이 플래그를 쓰면 --output도 있어야 한다(없으면 입력 파일을 제자리에서 고친다)
_NEEDS_OUTPUT = {FINALIZE: {"--strip-linesegarray"}}
# 거꾸로, --output은 이 플래그와 함께일 때만 파일을 만든다(없으면 스크립트가 쓰지 않아 거짓 실패가 난다)
_OUTPUT_NEEDS = {FINALIZE: "--strip-linesegarray"}

# extra_args로 넘길 수 있는 옵션(긴 이름과 짧은 이름 모두)
ALLOWED: dict[str, set[str]] = {
    rel: {name for long, short, _ in specs for name in (long, short) if name and long not in BLOCKED.get(rel, ())}
    for rel, specs in _SPECS.items()
}
SCRIPT_OPTIONS: dict[str, set[str]] = {rel: set(options) for rel, options in ALLOWED.items()}

_LONG = {rel: {name: long for long, short, _ in specs for name in (long, short) if name}
         for rel, specs in _SPECS.items()}
_KIND = {rel: {long: kind for long, _, kind in specs} for rel, specs in _SPECS.items()}

REFUSED = "이 옵션은 MCP로 넘길 수 없어요"
MISSING_PACKAGE = "문서 만들기에 필요한 python-hwpx 패키지가 없어요. setup.ps1을 다시 실행해 주세요"
NEED_OUTPUT = "output을 함께 주세요. 입력 파일을 제자리에서 고치는 일은 막아 두었어요"
OUTPUT_NEEDS_STRIP = ("output은 strip_linesegarray와 함께 줄 때만 써요. 줄 배치 기록을 지우지 않으면 새 파일을 "
                      "만들지 않아요. 점검만 하려면 output을 빼 주세요")


def _refuse(item: str) -> GuardError:
    return GuardError(f"{REFUSED}: {item}")


def _split_extra(rel: str, extra_args: list[str] | None) -> list[tuple[str, str | None]]:
    """extra_args를 (긴 옵션 이름, 값) 목록으로 바꾼다. 허용 안 된 옵션과 위치 인자는 거절한다."""
    pairs: list[tuple[str, str | None]] = []
    items = [str(a) for a in (extra_args or [])]
    index = 0
    while index < len(items):
        item = items[index]
        index += 1
        name, equals, value = item.partition("=")
        if not item.startswith("-") or name not in ALLOWED[rel]:
            raise _refuse(item)
        long = _LONG[rel][name]
        if _KIND[rel][long] == "f":
            if equals:
                raise _refuse(item)
            pairs.append((long, None))
            continue
        if not equals:
            if index >= len(items):
                raise GuardError(f"{name} 옵션에는 값이 필요해요")
            value = items[index]
            index += 1
        pairs.append((long, value))
    return pairs


def _run_hwpx(rel: str, positional: list, opts: dict[str, Any], extra_args: list[str] | None,
              write_opts: set[str], owned_dirs: list[Path] | None = None, outputs: list[Path] | None = None,
              timeout: int = 300):
    """opts를 인자로 펼쳐 스크립트를 돌린다(bool은 플래그, list는 반복, None은 건너뜀).
    쓰기 옵션(write_opts와 스크립트가 파일을 쓴다고 알린 옵션)의 값은 output_path를 거친다.
    돌려주는 것은 (실행 결과, 새로 만들 파일 목록)."""
    pairs = _split_extra(rel, extra_args)
    given = {k for k, v in opts.items() if v is not None and v is not False}
    for long, _ in pairs:
        if long in given and _KIND[rel][long] == "w":
            raise GuardError(f"{long} 옵션은 이미 정했어요. 한 번만 주세요")
    for key, value in opts.items():
        if value is not None and value is not False:
            pairs.append((key, True if value is True else value))
    effective = {long for long, _ in pairs}
    if effective & _NEEDS_OUTPUT.get(rel, set()) and "--output" not in effective:
        raise GuardError(NEED_OUTPUT)
    if rel in _OUTPUT_NEEDS and "--output" in effective and _OUTPUT_NEEDS[rel] not in effective:
        raise ValueError(OUTPUT_NEEDS_STRIP)
    args: list[str] = [str(p) for p in positional]
    outs: list[Path] = list(outputs or [])
    for long, value in pairs:
        values = value if isinstance(value, list) else [value]
        for item in values:
            args.append(long)
            if item is True or item is None:
                continue
            if long in write_opts or _KIND[rel][long] == "w":
                target = output_path(str(item))
                outs.append(target)
                item = target
            args.append(str(item))
    result = run_kit(rel, args, outputs=outs, owned_dirs=owned_dirs or [], timeout=timeout)
    return result, outs


def _done(run, outs, done: str, failed: str, **extra) -> dict:
    result = finish(run, done, failed, outs, **extra)
    if not run.ok and "No module named 'hwpx'" in run.stderr:
        result["summary"] = MISSING_PACKAGE
    return result


def _call(rel: str, positional: list, opts: dict[str, Any], extra_args: list[str] | None,
          done: str, failed: str, write_opts: set[str] | None = None, **extra) -> dict:
    run, outs = _run_hwpx(rel, positional, opts, extra_args, write_opts or set())
    return _done(run, outs, done, failed, **extra)


_EXTRA = Annotated[list[str] | None, Field(
    description="그 밖의 스크립트 옵션(예: [\"--layout\"]). 허용된 옵션만 받고 위치 인자는 받지 않아요")]


def _file(value: str | None) -> Path | None:
    return input_path(value) if value else None


# ---- 읽기·점검 ----

@logged("hwpx_analyze")
def hwpx_analyze(
    input: Annotated[str, Field(description=".hwpx 파일 경로")],
    extract_header: Annotated[str | None, Field(description="header.xml을 저장할 새 경로")] = None,
    extract_section: Annotated[str | None, Field(description="section XML을 저장할 새 경로")] = None,
    extra_args: _EXTRA = None,
) -> dict:
    """HWPX 문서의 구조(글자·문단 모양, 표, 구역)를 깊이 분석해 보여 줘요. 틀로 쓸 문서가 어떻게 생겼는지 살펴볼 때 써요."""
    src = input_path(input)
    return _call(ANALYZE, [src], {"--extract-header": extract_header, "--extract-section": extract_section},
                 extra_args, "문서 구조를 분석했어요", "문서 구조를 분석하지 못했어요")


@logged("hwpx_slots")
def hwpx_slots(
    input: Annotated[str, Field(description="틀로 쓸 .hwpx 경로")],
    output: Annotated[str | None, Field(description="슬롯 목록을 저장할 새 .json 경로. 비워 두면 결과에 실어요")] = None,
    preview_len: Annotated[int, Field(description="미리보기 글자 수")] = 80,
    no_empty_cells: Annotated[bool, Field(description="빈 표 칸은 빼요")] = False,
    pretty: Annotated[bool, Field(description="표 모양으로 요약해요")] = False,
    extra_args: _EXTRA = None,
) -> dict:
    """HWPX에서 고칠 수 있는 글 자리(문단·표 칸)와 그 키를 뽑아 줘요. hwpx_edit로 문단이나 칸을 채우기 전에 써요."""
    src = input_path(input)
    return _call(SLOTS, [src], {"--output": output, "--preview-len": preview_len,
                                "--no-empty-cells": no_empty_cells, "--pretty": pretty},
                 extra_args, "글 자리 목록을 뽑았어요", "글 자리 목록을 뽑지 못했어요", {"--output"})


@logged("hwpx_text")
def hwpx_text(
    input: Annotated[str, Field(description=".hwpx 파일 경로")],
    format: Annotated[str, Field(description="plain 또는 markdown")] = "plain",
    include_tables: Annotated[bool, Field(description="표 안의 글도 넣어요(plain일 때)")] = False,
    output: Annotated[str | None, Field(description="글을 저장할 새 경로. 비워 두면 결과에 실어요")] = None,
    extra_args: _EXTRA = None,
) -> dict:
    """HWPX의 글을 꺼내서 보여 줘요. 문서에 어떤 글이 들었는지 읽거나 고친 결과를 확인할 때 써요."""
    if format not in ("plain", "markdown"):
        raise ValueError("format은 plain 또는 markdown으로 주세요")
    src = input_path(input)
    return _call(TEXT, [src], {"--format": format, "--include-tables": include_tables, "--output": output},
                 extra_args, "글을 꺼냈어요", "글을 꺼내지 못했어요", {"--output"})


@logged("hwpx_validate")
def hwpx_validate(
    input: Annotated[str, Field(description=".hwpx 파일 경로")],
    layout: Annotated[bool, Field(description="줄 배치 위험 경고도 봐요")] = False,
    extra_args: _EXTRA = None,
) -> dict:
    """HWPX 파일의 구조가 올바른지 검사해요. 파일을 만들거나 고친 뒤 한글로 열기 전에 빠르게 확인할 때 써요."""
    src = input_path(input)
    return _call(VALIDATE, [src], {"--layout": layout}, extra_args, "구조 검사를 통과했어요",
                 "구조 검사에서 문제가 나왔어요")


@logged("hwpx_page_guard")
def hwpx_page_guard(
    reference: Annotated[str, Field(description="기준이 되는 원래 .hwpx 경로")],
    output: Annotated[str | None, Field(description="검사할 결과 .hwpx 경로(읽기만 해요)")] = None,
    json_out: Annotated[bool, Field(description="결과를 JSON으로 받아요")] = False,
    write_budget: Annotated[str | None, Field(description="글자 수 예산을 저장할 새 .json 경로")] = None,
    budget_profile: Annotated[str | None, Field(description="저장해 둔 글자 수 예산 .json 경로")] = None,
    write_structure: Annotated[str | None, Field(description="구조 지문을 저장할 새 .json 경로")] = None,
    structure_profile: Annotated[str | None, Field(description="저장해 둔 구조 지문 .json 경로")] = None,
    max_text_delta_ratio: Annotated[float | None, Field(description="전체 글 길이 허용 차이 비율")] = None,
    max_paragraph_delta_ratio: Annotated[float | None, Field(description="문단별 글 길이 허용 차이 비율")] = None,
    no_strict_paragraph_budget: Annotated[bool, Field(description="일반 문단은 정확한 글자 수를 요구하지 않아요")] = False,
    skip_text_drift: Annotated[bool, Field(description="글 길이 차이 검사를 건너뛰어요")] = False,
    allow_empty_fill: Annotated[bool, Field(description="빈 칸에 짧은 값을 채우는 일을 허용해요")] = False,
    max_empty_fill_chars: Annotated[int | None, Field(description="빈 칸에 채울 수 있는 최대 글자 수")] = None,
    extra_args: _EXTRA = None,
) -> dict:
    """고친 문서가 원래 문서와 비교해 글 길이·문단·표 구조가 얼마나 달라졌는지 보고 쪽이 밀릴 위험을 어림해요. 양식을 고칠 때 미리 점검하려고 쓰고, 쪽수를 세지는 않으니 실제 쪽수는 hangul_verify로 확인해 주세요."""
    ref = input_path(reference)
    opts = {
        "--output": _file(output), "--json": json_out, "--write-budget": write_budget,
        "--budget-profile": _file(budget_profile), "--write-structure": write_structure,
        "--structure-profile": _file(structure_profile), "--max-text-delta-ratio": max_text_delta_ratio,
        "--max-paragraph-delta-ratio": max_paragraph_delta_ratio,
        "--no-strict-paragraph-budget": no_strict_paragraph_budget, "--skip-text-drift": skip_text_drift,
        "--allow-empty-fill": allow_empty_fill, "--max-empty-fill-chars": max_empty_fill_chars,
    }
    return _call(PAGE_GUARD, [], {"--reference": ref, **opts}, extra_args,
                 "쪽 밀림 위험 점검을 통과했어요. 실제 쪽수는 hangul_verify로 확인해 주세요",
                 "쪽 밀림 위험 점검에서 문제가 나왔어요", {"--write-budget", "--write-structure"})


@logged("hwpx_content_guard")
def hwpx_content_guard(
    input: Annotated[str, Field(description="검사할 .hwpx 경로")],
    reference: Annotated[str | None, Field(description="원래 .hwpx 경로(옛 글이 남았는지 볼 때)")] = None,
    max_unchanged_ratio: Annotated[float | None, Field(description="원본과 같은 긴 줄의 최대 허용 비율")] = None,
    rules: Annotated[str | None, Field(description="검사 규칙 .json 경로")] = None,
    forbid: Annotated[list[str] | None, Field(description="남으면 안 되는 글")] = None,
    forbid_regex: Annotated[list[str] | None, Field(description="남으면 안 되는 정규식")] = None,
    require: Annotated[list[str] | None, Field(description="꼭 들어 있어야 하는 글")] = None,
    require_regex: Annotated[list[str] | None, Field(description="꼭 맞아야 하는 정규식")] = None,
    placeholder_regex: Annotated[list[str] | None, Field(description="자리 표시로 볼 정규식")] = None,
    no_default_placeholders: Annotated[bool, Field(description="기본 자리 표시 검사를 꺼요")] = False,
    json_out: Annotated[bool, Field(description="결과를 JSON으로 받아요")] = False,
    extra_args: _EXTRA = None,
) -> dict:
    """고친 문서에 옛 글이나 자리 표시({{…}} 같은 것)가 남았는지, 꼭 있어야 할 글이 빠졌는지 검사해요. 올해용으로 고친 뒤 빠뜨린 곳을 찾을 때 써요."""
    src = input_path(input)
    opts = {"--reference": _file(reference), "--max-unchanged-ratio": max_unchanged_ratio,
            "--rules": _file(rules), "--forbid": forbid, "--forbid-regex": forbid_regex,
            "--require": require, "--require-regex": require_regex, "--placeholder-regex": placeholder_regex,
            "--no-default-placeholders": no_default_placeholders, "--json": json_out}
    return _call(CONTENT_GUARD, [src], opts, extra_args, "내용 검사를 통과했어요", "내용 검사에서 문제가 나왔어요")


@logged("gonmun_lint")
def gonmun_lint(
    hwpx: Annotated[str | None, Field(description="검수할 .hwpx 경로")] = None,
    file: Annotated[str | None, Field(description="검수할 글 파일(.txt) 경로")] = None,
    format: Annotated[str, Field(description="json 또는 text")] = "json",
    extra_args: _EXTRA = None,
) -> dict:
    """공문서 작성법(항목 기호, 날짜·시간 쓰기 등)에 맞는지 자동으로 검수해요. 공문을 쓴 뒤 형식을 확인할 때 써요."""
    if not hwpx and not file:
        raise ValueError("hwpx나 file 중 하나는 주세요")
    if format not in ("json", "text"):
        raise ValueError("format은 json 또는 text로 주세요")
    opts = {"--hwpx": _file(hwpx), "--file": _file(file), "--format": format}
    return _call(GONMUN, [], opts, extra_args, "공문서 검수를 마쳤어요", "공문서 검수에서 문제가 나왔어요")


# ---- 만들기·고치기 ----

@logged("hwpx_edit")
def hwpx_edit(
    input: Annotated[str, Field(description="고칠 .hwpx 경로(그대로 두고 새 파일을 만들어요)")],
    output: Annotated[str, Field(description="새로 만들 .hwpx 경로(있는 파일이면 안 돼요)")],
    replace: Annotated[list[str] | None, Field(description="글 바꾸기 목록. 각 항목은 \"옛글=새글\"")] = None,
    replace_json: Annotated[str | None, Field(description="바꾸기 목록 .json 경로")] = None,
    cell: Annotated[list[str] | None, Field(description="표 칸 채우기 목록(좌표는 0부터)")] = None,
    paragraph: Annotated[list[str] | None, Field(description="문단 번호로 글 넣기 목록")] = None,
    paragraph_json: Annotated[str | None, Field(description="문단 글 .json 경로")] = None,
    slot: Annotated[list[str] | None, Field(description="hwpx_slots의 키로 글 넣기 목록(예: p:12=본문)")] = None,
    slot_json: Annotated[str | None, Field(description="슬롯 글 .json 경로")] = None,
    max_hangul_run: Annotated[int | None, Field(description="띄어쓰기 없이 이어진 한글 최대 길이(0이면 검사 안 해요)")] = None,
    allow_over_budget: Annotated[bool, Field(description="글자 수 예산 검사를 건너뛰어요")] = False,
    extra_args: _EXTRA = None,
) -> dict:
    """HWPX의 글을 바꾸거나 표 칸·문단을 채워 새 파일로 저장해요. 서식은 그대로 두고 글만 고칠 때 써요."""
    src = input_path(input)
    opts = {"--output": output, "--replace": replace, "--replace-json": _file(replace_json), "--cell": cell,
            "--paragraph": paragraph, "--paragraph-json": _file(paragraph_json), "--slot": slot,
            "--slot-json": _file(slot_json), "--max-hangul-run": max_hangul_run,
            "--allow-over-budget": allow_over_budget}
    return _call(EDIT, [src], opts, extra_args, "글을 고쳐 새 파일로 저장했어요", "글을 고치지 못했어요",
                 {"--output"})


@logged("hwpx_create")
def hwpx_create(
    input: Annotated[str, Field(description="내용이 든 .md 또는 .json 경로")],
    output: Annotated[str, Field(description="새로 만들 .hwpx 경로(있는 파일이면 안 돼요)")],
    format: Annotated[str, Field(description="md, json, auto 중 하나")] = "auto",
    extra_args: _EXTRA = None,
) -> dict:
    """마크다운이나 JSON 내용으로 새 HWPX 문서를 만들어요. 틀 없이 간단한 문서를 처음부터 만들 때 써요."""
    if format not in ("md", "json", "auto"):
        raise ValueError("format은 md, json, auto 중 하나로 주세요")
    src = input_path(input)
    return _call(CREATE, [], {"--input": src, "--output": output, "--format": format}, extra_args,
                 "새 문서를 만들었어요", "새 문서를 만들지 못했어요", {"--output"})


@logged("hwpx_build")
def hwpx_build(
    output: Annotated[str, Field(description="새로 만들 .hwpx 경로(있는 파일이면 안 돼요)")],
    template: Annotated[str | None, Field(description="문서 종류 틀 이름(base, gonmun, report, minutes, proposal)")] = None,
    header: Annotated[str | None, Field(description="바꿔 끼울 header.xml 경로")] = None,
    section: Annotated[str | None, Field(description="바꿔 끼울 section0.xml 경로")] = None,
    title: Annotated[str | None, Field(description="문서 제목")] = None,
    creator: Annotated[str | None, Field(description="문서 작성자")] = None,
    extra_args: _EXTRA = None,
) -> dict:
    """틀(템플릿)에 header·section XML을 끼워 새 HWPX를 조립해요. 글을 직접 XML로 짠 문서를 만들 때 써요."""
    opts = {"--template": template, "--header": _file(header), "--section": _file(section),
            "--title": title, "--creator": creator, "--output": output}
    return _call(BUILD, [], opts, extra_args, "문서를 조립했어요", "문서를 조립하지 못했어요", {"--output"})


@logged("hwpx_finalize")
def hwpx_finalize(
    input: Annotated[str, Field(description=".hwpx 파일 경로")],
    output: Annotated[str | None, Field(description="줄 배치 기록을 지운 새 .hwpx 경로(strip_linesegarray와 함께 줘요)")] = None,
    strip_linesegarray: Annotated[bool, Field(description="줄 배치 기록을 지워 한글이 다시 계산하게 해요(output 필요)")] = False,
    layout: Annotated[bool, Field(description="표 밀도·들여쓰기 경고를 봐요")] = False,
    json_path: Annotated[str | None, Field(description="보고서를 저장할 새 .json 경로")] = None,
    extra_args: _EXTRA = None,
) -> dict:
    """HWPX의 줄 배치 기록을 정리하고 줄 배치 위험을 점검해요. 한글을 열지는 않으니 한글로 여는 확인은 hangul_verify로 해 주세요."""
    src = input_path(input)
    opts = {"--output": output, "--strip-linesegarray": strip_linesegarray, "--layout": layout,
            "--json": json_path}
    return _call(FINALIZE, [src], opts, extra_args, "마무리 점검을 마쳤어요. 한글로 여는 확인은 hangul_verify로 해 주세요",
                 "마무리 점검에서 문제가 나왔어요", {"--output", "--json"})


@logged("hwpx_fix_namespaces")
def hwpx_fix_namespaces(
    input: Annotated[str, Field(description=".hwpx 파일 경로")],
    output: Annotated[str, Field(description="새로 만들 .hwpx 경로(있는 파일이면 안 돼요)")],
    extra_args: _EXTRA = None,
) -> dict:
    """HWPX XML의 이름 공간 표기를 한글이 쓰는 모양으로 정리해요. 만든 파일이 한글에서 안 열릴 때 써요."""
    src = input_path(input)
    return _call(FIX_NS, [src], {"--output": output}, extra_args, "이름 공간을 정리해 새 파일로 저장했어요",
                 "이름 공간을 정리하지 못했어요", {"--output"})


# ---- 풀기·묶기 ----

@logged("hwpx_pack")
def hwpx_pack(
    input_dir: Annotated[str, Field(description="hwpx_unpack으로 푼 폴더 경로")],
    output: Annotated[str, Field(description="새로 만들 .hwpx 경로(있는 파일이면 안 돼요)")],
    extra_args: _EXTRA = None,
) -> dict:
    """풀어서 고친 XML 폴더를 다시 HWPX 파일로 묶어요. 폴더 안 XML을 직접 고친 뒤에 써요."""
    folder = resolve_path(input_dir)
    if not folder.is_dir():
        raise FileNotFoundError(f"폴더가 없어요: {folder}")
    out = output_path(output)
    run, outs = _run_hwpx(PACK, [folder, out], {}, extra_args, set(), outputs=[out])
    return _done(run, outs, "HWPX로 묶었어요", "HWPX로 묶지 못했어요")


@logged("hwpx_unpack")
def hwpx_unpack(
    input: Annotated[str, Field(description=".hwpx 파일 경로")],
    output_dir: Annotated[str, Field(description=".runtime 안의 아직 없는 폴더 경로")],
    pretty: Annotated[bool, Field(description="XML을 보기 좋게 정리해요(들여다보기용이라 다시 묶으면 안 돼요)")] = False,
    extra_args: _EXTRA = None,
) -> dict:
    """HWPX를 폴더로 풀어 XML을 직접 볼 수 있게 해요. 표·글상자 같은 속을 들여다보거나 XML을 고칠 때 써요."""
    src = input_path(input)
    target = resolve_path(output_dir)
    inside = paths.relative_parts(target, paths.runtime_dir())
    if not inside or guards.is_in_original(target):
        raise GuardError(f"푼 파일은 .runtime 안의 새 폴더에만 둘 수 있어요: {paths.runtime_dir()}")
    if target.exists():
        raise GuardError(f"이미 있는 폴더예요. 없는 폴더 경로를 주세요: {target}")
    run, _ = _run_hwpx(UNPACK, [src, target], {"--pretty": pretty}, extra_args, set(), owned_dirs=[target])
    files = sum(1 for p in target.rglob("*") if p.is_file()) if target.is_dir() else 0
    result = _done(run, [], f"폴더로 풀었어요: 파일 {files}개", "폴더로 풀지 못했어요",
                   output_dir=str(target), files=files)
    result["ok"] = result["ok"] and target.is_dir()
    return result


TOOLS = (hwpx_analyze, hwpx_slots, hwpx_edit, hwpx_create, hwpx_build, hwpx_validate, hwpx_text,
         hwpx_page_guard, hwpx_content_guard, hwpx_finalize, hwpx_fix_namespaces, gonmun_lint, hwpx_pack,
         hwpx_unpack)


def register(mcp: FastMCP) -> None:
    """외부 hwpx 스킬 도구를 단다(묶음 extra). 도구 설명은 함수 설명글이다."""
    for fn in TOOLS:
        mcp.add_tool(fn, description=inspect.cleandoc(fn.__doc__))
