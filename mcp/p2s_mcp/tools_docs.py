"""올해용·도식·협업 위치 도구(스킬 p2s-updating-yearly-hwp-docs, p2s-hwpx-diagram, p2s-hwpx-collaboration-map).

키트 스크립트를 runner로 돌린다. 만드는 파일은 모두 guards.check_output을 거치고(원본/ 금지, 덮어쓰기 금지),
도구가 스스로 쓰는 임시 입력은 mcp_dir()/tmp/<uuid>.*에 새로 만들어 쓰고 지운다. 묶음 extra.
"""

import inspect
import json
import re
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from . import guards, paths, runner
from .com_lock import hangul_lock
from .guards import GuardError
from .results import from_run, logged
from .tools_verify import TRIMMED_NOTE, _input, _path

GROUP = "extra"

YEARLY = "p2s-updating-yearly-hwp-docs/scripts"
OUTLINE = f"{YEARLY}/outline.py"
STYLES = f"{YEARLY}/styles.py"
MARK_EDITS = f"{YEARLY}/mark_edits.py"
FINALIZE_BLACK = f"{YEARLY}/finalize_black.py"
WRAP_EST = f"{YEARLY}/wrap_est.py"
DIAGRAM = "p2s-hwpx-diagram/scripts"
DEMO = f"{DIAGRAM}/example_demo.py"
INVENTORY = "p2s-hwpx-collaboration-map/scripts/inventory.py"

# 이 모듈이 스크립트마다 넘기는 옵션(skills_dir() 기준 경로). 스크립트 옵션이 바뀌면 동기화 시험이 알려 준다.
SCRIPT_OPTIONS: dict[str, set[str]] = {
    OUTLINE: set(),
    STYLES: set(),
    MARK_EDITS: set(),
    FINALIZE_BLACK: {"--color"},
    WRAP_EST: {"--cap1", "--cap2", "--prefix", "-a"},
    DEMO: set(),
    INVENTORY: {"--output"},
}

# 즉석 스크립트가 import할 수 있는 키트 스크립트 폴더(skills_dir() 기준)
BUILD_PATHS = (DIAGRAM, "hwpx/scripts", "p2s-hwpx-verify/scripts", YEARLY)
ONLY_KIT_SCRIPTS = "작업 폴더나 .runtime 안의 .py 파일만 돌릴 수 있어요"
DELETE_NOTE = "지운 글자는 파랗게 표시할 수 없어요. 새로 넣은 글자만 파랗게 돼요"
BUILD_TIMEOUT = 600


# ---- 공통 ----

def _run(rel: str, args, **kwargs) -> runner.RunResult:
    return runner.run_script(paths.script(rel), [str(a) for a in args], cwd=paths.kit_root(), **kwargs)


def _check_color(color) -> None:
    """스크립트가 색 값을 header.xml에 그대로 넣으므로 #RRGGBB만 받는다."""
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
        raise ValueError("color는 #0000FF 같은 6자리 색 값으로 주세요")


def _same(a: Path, b: Path) -> bool:
    return paths.norm_parts(a) == paths.norm_parts(b)


def _output(src: Path, value: str) -> Path:
    """만들 파일 경로. 입력과 같으면 거절하고, 원본/·있는 파일도 거절한다."""
    target = _path(value)
    if _same(src, target):
        raise GuardError("결과 파일은 입력 파일과 다른 이름이어야 해요. 새 이름은 next_version_path 도구로 받으세요")
    return guards.check_output(value)


@contextmanager
def _temp_input(suffix: str, text: str):
    """mcp_dir()/tmp/<uuid><suffix>에 새로 쓰고, 끝나면 지운다."""
    directory = paths.mcp_dir() / "tmp"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{uuid.uuid4().hex}{suffix}"
    with open(path, "x", encoding="utf-8") as f:
        f.write(text)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def _tail(run: runner.RunResult) -> str:
    """실패 이유로 보여 줄 오류 마지막 줄."""
    lines = run.stderr.strip().splitlines()
    return lines[-1] if lines else ""


def _finish(run: runner.RunResult, done: str, failed: str, outs: list[Path], **extra) -> dict:
    """출력 파일이 다 생겼고 스크립트가 잘 끝났을 때만 성공으로 본다. 길어서 잘린 출력은 full_output으로 알린다."""
    made = all(p.is_file() for p in outs)
    ok = run.ok and made
    if ok:
        summary = done
    else:
        summary = failed + (f": {_tail(run)}" if _tail(run) else "")
    if run.stdout_file:
        extra["full_output"] = run.stdout_file
        summary = f"{summary}. {TRIMMED_NOTE}"
    result = from_run(run, summary, outputs=outs, **extra)
    result["ok"] = ok
    return result


# ---- 읽기 ----

@logged("hwpx_outline")
def hwpx_outline(file: Annotated[str, Field(description=".hwpx 파일 경로")]) -> dict:
    """HWPX 본문을 문단 순서대로 훑어 문단·표·그림의 위치와 글자 모양 번호를 보여 줘요. 작년 문서를 올해용으로 고치기 전에 어느 글이 어느 줄에 있는지 볼 때 써요."""
    run = _run(OUTLINE, [_input(file)])
    return _finish(run, "문단 목록을 뽑았어요", "문단 목록을 뽑지 못했어요", [])


@logged("hwpx_styles")
def hwpx_styles(file: Annotated[str, Field(description=".hwpx 파일 경로")]) -> dict:
    """HWPX의 표 크기와 쓰인 글자·문단 모양(글꼴, 크기, 색, 줄 간격)을 정리해 보여 줘요. 올해용으로 고치기 전에 양식의 모양을 파악할 때 써요."""
    run = _run(STYLES, [_input(file)])
    return _finish(run, "글자·문단 모양을 정리했어요", "글자·문단 모양을 읽지 못했어요", [])


@logged("hwpx_inventory")
def hwpx_inventory(
    file: Annotated[str, Field(description=".hwpx 파일 경로")],
    output: Annotated[str | None, Field(description="목록을 저장할 새 .json 경로. 비워 두면 결과에 바로 실어요")] = None,
) -> dict:
    """HWPX의 표·그림·도형·칸의 종류와 위치 목록을 만들어요(읽기만 해요). 사용자와 표·그림·칸을 부를 이름과 위치를 정할 때 써요."""
    src = _input(file)
    out = _output(src, output) if output else None
    run = _run(INVENTORY, [src, *(["--output", out] if out else [])], outputs=[out] if out else [])
    data = None
    try:
        data = json.loads(runner.full_stdout(run) if not out else out.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        pass
    counts = data.get("counts") if isinstance(data, dict) else None
    extra = {"counts": counts}
    if counts is not None and out is None:
        extra["inventory"] = data  # 저장하지 않았으면 결과에 담는다
    done = "객체 목록을 만들었어요" + (f": {counts}" if counts else "")
    result = _finish(run, done, "객체 목록을 만들지 못했어요", [out] if out else [], **extra)
    if counts is None and result["ok"]:
        result["ok"], result["summary"] = False, "객체 목록을 읽지 못했어요"
    return result


# ---- 올해용 고치기 ----

@logged("mark_edits")
def mark_edits(
    input: Annotated[str, Field(description="작년 .hwpx 경로")],
    edits: Annotated[dict, Field(description='{"color": "#0000FF", "edits": [{"old": 옛 글, "new": [[글, 파랗게 할지(true/false)], ...], "count": 바꿀 곳 수(기본 1)}]}. "old"는 글자 모양이 한 가지인 한 줄 안의 글이어야 해요')],
    output: Annotated[str, Field(description="새로 만들 .hwpx 경로(있는 파일이면 안 돼요)")],
) -> dict:
    """작년 문서의 글을 올해 글로 바꾸고 바뀐 곳만 파란 글자로 표시해 검토용 초안을 만들어요. 올해용으로 고칠 때 먼저 쓰고, 사용자가 파란 곳을 보고 직접 고쳐요."""
    src = _input(input)
    out = _output(src, output)
    if "color" in edits:
        _check_color(edits["color"])
    if not isinstance(edits.get("edits"), list):
        raise ValueError('edits에는 "edits" 목록이 있어야 해요')
    with _temp_input(".json", json.dumps(edits, ensure_ascii=False)) as spec:
        run = _run(MARK_EDITS, [src, spec, out], outputs=[out])
    done = f"바뀐 곳을 파랗게 표시한 초안을 만들었어요. {DELETE_NOTE}"
    return _finish(run, done, "파란 표시 초안을 만들지 못했어요", [out], note=DELETE_NOTE)


@logged("finalize_black")
def finalize_black(
    input: Annotated[str, Field(description="파란 표시가 든 .hwpx 경로")],
    output: Annotated[str, Field(description="새로 만들 검은 글자 .hwpx 경로(있는 파일이면 안 돼요)")],
    color: Annotated[str, Field(description="검게 바꿀 글자 색")] = "#0000FF",
) -> dict:
    """검토용 초안의 파란 글자를 모두 검은색으로 바꿔 최종본을 만들어요. 사용자가 파란 곳을 다 고친 뒤에 쓰고, 끝나면 check_pdf로 확인해요."""
    _check_color(color)
    src = _input(input)
    out = _output(src, output)
    run = _run(FINALIZE_BLACK, [src, out, "--color", color], outputs=[out])
    return _finish(run, "글자를 검은색으로 바꿨어요. check_pdf로 확인해 주세요", "검은 최종본을 만들지 못했어요", [out])


# ---- 줄 나눔 어림 ----

@logged("wrap_estimate")
def wrap_estimate(
    lines: Annotated[list[str], Field(description="한 줄에 글머리 하나씩 넣을 글 목록")],
    cap1: Annotated[float, Field(description="첫 줄에 들어가는 글자 너비 수(앞 글머리 포함)")] = 33.0,
    cap2: Annotated[float, Field(description="둘째 줄부터 들어가는 글자 너비 수")] = 31.3,
    prefix: Annotated[str | None, Field(description="줄 앞에 붙는 글머리. 비워 두면 \" - \"")] = None,
    show_all: Annotated[bool, Field(description="문제 없는 줄도 모두 보여 줘요")] = False,
) -> dict:
    """만들기 전에 한글이 각 줄을 어떻게 나눌지 어림해 1~2글자만 남는 줄(ORPHAN)과 끝에 걸치는 줄(EDGE)을 찾아요. 쪽수를 정해 줄인 판을 만들 때 글을 정하기 전에 써요."""
    if cap1 <= 0 or cap2 <= 0:
        raise ValueError("cap1과 cap2는 0보다 크게 주세요")
    text = "\n".join(" ".join(str(line).split("\n")) for line in lines) + "\n"
    args = ["--cap1", cap1, "--cap2", cap2]
    if prefix is not None:
        args += ["--prefix", prefix]
    if show_all:
        args.append("-a")
    with _temp_input(".txt", text) as src:
        run = _run(WRAP_EST, [src, *args])
    flagged = sum(1 for line in runner.full_stdout(run).splitlines() if re.search(r"\b(ORPHAN|EDGE)\b", line))
    done = f"줄 나눔을 어림했어요. 확인할 줄 {flagged}개" if flagged else "줄 나눔을 어림했어요. 문제 줄은 없어요"
    return _finish(run, done, "줄 나눔을 어림하지 못했어요", [], flagged=flagged)


# ---- 도식 ----

@logged("diagram_demo")
def diagram_demo(
    base: Annotated[str, Field(description="기준 .hwpx 경로(읽기만 해요)")],
    output: Annotated[str, Field(description="새로 만들 .hwpx 경로(있는 파일이면 안 돼요)")],
) -> dict:
    """기준 문서 첫 구역 끝에 둥근 바탕 그림과 글상자 둘을 한 그룹으로 넣은 도식 견본을 만들어요. 한글에 도식·카드를 넣기 전에 만드는 방법을 확인할 때 써요."""
    src = _input(base)
    out = _output(src, output)
    run = _run(DEMO, [src, out], outputs=[out])
    return _finish(run, "도식 견본을 만들었어요. hwpx_doctor와 hangul_verify로 확인해 주세요",
                   "도식 견본을 만들지 못했어요", [out])


# ---- 즉석 스크립트 ----

def _build_script(value: str) -> Path:
    """작업 폴더나 .runtime 안의 .py만. 원본/ 안은 안 된다."""
    script = _path(value)
    inside = any(paths.relative_parts(script, base) for base in (paths.jobs_dir(), paths.runtime_dir()))
    if not inside or script.suffix.lower() != ".py" or guards.is_in_original(script):
        raise GuardError(ONLY_KIT_SCRIPTS)
    if not script.is_file():
        raise FileNotFoundError(f"파일이 없어요: {script}")
    return script


@logged("run_build_script")
def run_build_script(
    script: Annotated[str, Field(description="돌릴 .py 경로(작업 폴더나 .runtime 안)")],
    args: Annotated[list[str] | None, Field(description="스크립트에 넘길 값")] = None,
    outputs: Annotated[list[str] | None, Field(description="스크립트가 새로 만들 파일 경로들")] = None,
    timeout: Annotated[int, Field(description="제한 시간(초)")] = BUILD_TIMEOUT,
) -> dict:
    """도식·올해용 파일을 만들려고 즉석에서 짠 파이썬 스크립트를 돌려요. 즉석에서 짠 스크립트도 이 도구로 돌리면 원본 보호가 걸려요. 스크립트는 hwpx_objkit, edit_hwpx 같은 키트 모듈을 가져다 쓸 수 있어요."""
    if timeout < 1:
        raise ValueError("timeout은 1초 이상으로 주세요")
    src = _build_script(script)
    outs = [guards.check_output(o) for o in (outputs or [])]
    extra_paths = [paths.skills_dir() / rel for rel in BUILD_PATHS]
    with hangul_lock():  # 스크립트가 한글 COM을 부를 수도 있다
        run = runner.run_script(src, [str(a) for a in (args or [])], outputs=outs, timeout=timeout,
                                extra_paths=extra_paths, cwd=src.parent)
    if run.timed_out:
        failed = f"스크립트가 {timeout}초 안에 끝나지 않았어요"
    else:
        failed = "스크립트가 끝까지 돌지 못했어요"
    return _finish(run, "스크립트를 돌렸어요", failed, outs)


def register(mcp: FastMCP) -> None:
    """올해용·도식·협업 위치 도구를 단다(묶음 extra). 도구 설명은 함수 설명글이다."""
    for fn in (hwpx_outline, hwpx_styles, mark_edits, finalize_black, wrap_estimate, diagram_demo,
               run_build_script, hwpx_inventory):
        mcp.add_tool(fn, description=inspect.cleandoc(fn.__doc__))
