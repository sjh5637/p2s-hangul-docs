"""미리보기 창 도구(묶음 core). 화면 파일은 preview_static/에 있고, 상태는 preview.py가 쓴다.

한글 확인(hangul_verify)이 끝날 때마다 미리보기는 저절로 바뀐다(tools_verify의 훅). 여기 도구는 창을 켜는 일과
에이전트가 지금 하는 일을 알리는 일만 한다. 창을 다시 띄우거나 앞으로 끌어오지 않는다.
"""

import inspect
import os
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from . import preview
from .jobs import NO_SCREEN, can_open_on_screen, resolve_job
from .results import logged

GROUP = "core"

WAITING = "대기 중"
JOB_HELP = "작업 번호나 작업 폴더 이름(예: 1, 01, 01_계획서)"
# 한글 확인은 길어야 420초(tools_verify.HANGUL_TIMEOUT)다. 시계가 이보다 오래 돌고 있으면 세션이 끊긴 것으로 본다
STALE_TIMER = 600


@logged("preview_open")
def preview_open(job: Annotated[str, Field(description=JOB_HELP)]) -> dict:
    """선생님이 미리보기를 켜 달라고 할 때만 써요. 그 작업의 미리보기 창(브라우저 쪽)을 사용자 화면에 띄워요. 한 번 켜 두면 한글 확인이 끝날 때마다 저절로 바뀌니 다시 켜지 않아도 돼요."""
    folder = resolve_job(job)
    if not can_open_on_screen():
        return {"ok": False, "summary": f"{NO_SCREEN}. 미리보기 창은 한글이 있는 Windows PC에서 써요"}
    index = preview.ensure_page(job)
    if not index.is_file():
        raise FileNotFoundError("미리보기 화면 파일(index.html)을 준비하지 못했어요. 키트 설치를 확인해 주세요")
    summary = f"{folder.name} 미리보기를 켰어요"
    if not (index.parent / "state.json").is_file():
        preview.set_status(job, WAITING)  # 아직 아무 상태도 없으면 머리줄만 있는 상태를 둔다
    elif preview.reset_stale_timer(job, WAITING, STALE_TIMER):
        summary += f". 멈춰 있던 '확인 중' 표시는 '{WAITING}'으로 바꿨어요"
    os.startfile(str(index))
    return {"ok": True, "summary": summary, "index": str(index)}


@logged("preview_status")
def preview_status(
    job: Annotated[str, Field(description=JOB_HELP)],
    status: Annotated[str, Field(description="맨 위 첫 줄에 보일 지금 하는 일(짧게, 예: 2쪽 '추진 일정' 표 고치는 중)")],
    note: Annotated[str | None, Field(description="그 아래 둘째 줄에 덧붙일 말. 주지 않으면 그대로 두고, 빈 글이면 지워요")] = None,
) -> dict:
    """미리보기 맨 위 초록 줄에 지금 하는 일을 적어요(첫 줄 status, 둘째 줄 note). 한글로 확인할 때는 저절로 바뀌니, 그 밖에 시간이 걸리는 일이나 선생님 확인을 기다릴 때 알려 주세요."""
    text = " ".join(str(status).split())
    if not text:
        raise ValueError("지금 하는 일(status)을 짧게 적어 주세요")
    preview.set_status(job, text, note=note)
    return {"ok": True, "summary": f"미리보기 맨 위 줄을 바꿨어요: {text}"}


def register(mcp: FastMCP) -> None:
    """미리보기 도구를 단다(묶음 core)."""
    for fn in (preview_open, preview_status):
        mcp.add_tool(fn, description=inspect.cleandoc(fn.__doc__))
