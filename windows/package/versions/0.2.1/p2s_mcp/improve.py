"""보완 기록과 점검(묶음 core). 쓰면서 막힌 곳을 docs/MCP_보완목록.md에 모으고, 사용 기록으로 요약한다."""

import inspect
import json
import re
from datetime import date

from mcp.server.fastmcp import FastMCP

from . import paths
from .results import logged

GROUP = "core"

LIST_NAME = "MCP_보완목록.md"
DUE_PENDING = 5  # 처리 안 된 줄이 이만큼 쌓이면 점검
SLOW_SEC = 60.0
FAIL_RATE = 0.3
FAIL_MIN_CALLS = 3
COLUMNS = "| 날짜 | 도구 | 무엇이 안 됐나 | 어떻게 풀었나 | 쓴 스크립트 위치 | 처리 |"

HEADER = f"""# MCP 보완 목록

쓰면서 막힌 곳을 모아 MCP를 고쳐 나가기 위한 목록이에요. 에이전트가 `note_improvement` 도구로 한 줄씩 덧붙이고, `review_improvements` 도구가 이 목록과 사용 기록을 합쳐 요약해요.

## 쓰는 법

- 언제 남기나: MCP 도구가 안 맞아 직접 스크립트로 풀었거나, 도구가 틀린 결과를 냈거나, 있으면 좋을 도구가 생겼을 때 한 줄을 남겨요. 남긴 뒤 사용자에게 한 줄로 알려요.
- 형식: 아래 표에 한 줄이에요. 날짜 | 도구(없는 도구면 "새 도구") | 무엇이 안 됐나 | 어떻게 풀었나 | 쓴 스크립트 위치 | 처리(처음엔 빈칸).
- 개인정보 금지: 학교·사람 이름과 문서 내용은 쓰지 않아요. 작업 폴더는 `작업/NN`처럼 번호만 적어요.
- 도구로 올리는 기준: 두 작업 이상에서 쓰였거나 사용자가 요청하면 도구로 올림. 순서는 스킬 스크립트로 옮김, 실제 작업 파일로 시험, MCP 도구 추가, 옵션 어긋남 시험, 스킬 설명서에 한 줄, `mcp/CHANGELOG.md` 순이에요.
- 정리 기준: 작업 다섯 개 동안 0회면 기본 묶음에서 빼자고 제안해요. 지우지 않아요. 고르는 건 사용자예요.
- 점검 시점: 처리 안 된 줄이 5개 이상이면 점검해요. 작업 하나를 마무리할 때도 해요.
- 처리한 줄은 지우지 않고 처리 칸에 `처리: 날짜, 판`을 적어요.

## 목록

{COLUMNS}
|---|---|---|---|---|---|
"""

_JOB_NUM = re.compile(r"(작업[/\\])(\d+)_[^/\\|\s]*")  # 디스크에 없는 작업 폴더 이름용
# 드라이브 글자 경로. 폴더 이름에는 공백이 있을 수 있고, 마지막 조각(파일 이름)만 남긴다
_DRIVE_PATH = re.compile(r"[A-Za-z]:[\\/](?:[^\\/|\r\n]*[\\/])*([^\\/|\s]*)")
_USER_DIR = re.compile(r"[\\/]Users[\\/][^\\/|\s]+")


def _shorten_jobs(text: str) -> str:
    """작업 폴더 이름을 번호로 줄인다. 디스크에 있는 폴더 이름은 통째로(공백 포함), 없는 것은 숫자_ 꼴만."""
    try:
        names = sorted((p.name for p in paths.jobs_dir().iterdir() if p.is_dir()), key=len, reverse=True)
    except OSError:
        names = []
    for name in names:
        m = re.match(r"\d+", name)
        if not m or name == m.group(0):
            continue
        num = m.group(0)
        text = re.sub(r"작업[/\\]" + re.escape(name), "작업/" + num, text)
        text = text.replace(name, num)
    return _JOB_NUM.sub(lambda m: "작업/" + m.group(2), text)
_DATE_ROW = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|")

_server: FastMCP | None = None  # register가 받아 둔 서버. 등록된 도구 목록을 부를 때 보려고


def _list_path():
    return paths.docs_dir() / LIST_NAME


def _clean(value: str | None) -> str:
    """표 한 칸에 들어갈 글로 바꾼다. 작업 폴더 이름은 번호만, 세로선·줄바꿈은 표를 깨지 않게."""
    text = _shorten_jobs(str(value or ""))
    text = _DRIVE_PATH.sub(lambda m: "<경로>" + ("\\" + m.group(1) if m.group(1) else ""), text)
    text = _USER_DIR.sub("<경로>", text)
    text = text.replace("|", "／").replace("\r", " ").replace("\n", " ")
    return " ".join(text.split())


def _pending_rows() -> int:
    try:
        lines = _list_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0
    count = 0
    for line in lines:
        if not _DATE_ROW.match(line.strip()):
            continue
        cells = line.strip().strip("|").split("|")
        if not cells[-1].strip():
            count += 1
    return count


def _ensure_document() -> None:
    path = _list_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8") as f:  # 둘이 동시에 만들어도 한쪽만 만든다
            f.write(HEADER)
    except FileExistsError:
        pass


def note_improvement(tool: str, problem: str, workaround: str, script: str | None = None) -> dict:
    """MCP 도구가 안 맞아 직접 스크립트로 풀었거나, 도구가 틀린 결과를 냈거나, 있으면 좋을 도구가 생겼을 때 보완 목록(docs/MCP_보완목록.md)에 한 줄을 남겨요.
    tool은 안 맞은 도구 이름(없는 도구면 "새 도구"), problem은 무엇이 안 됐는지, workaround는 어떻게 풀었는지, script는 쓴 스크립트 위치(선택)예요.
    학교·사람 이름과 문서 내용은 쓰지 마세요. 작업 폴더 이름은 번호만 남겨요. 남긴 뒤 사용자에게 한 줄로 알려 주세요."""
    cells = [date.today().isoformat(), _clean(tool), _clean(problem), _clean(workaround), _clean(script) or "-"]
    row = "| " + " | ".join(cells) + " |  |\n"  # 마지막 처리 칸은 빈칸
    _ensure_document()
    path = _list_path()
    data = row.encode("utf-8")
    try:
        needs_break = path.stat().st_size > 0 and not path.read_bytes().endswith(b"\n")
    except OSError:
        needs_break = False
    with open(path, "ab") as f:  # 둘 이상의 서버가 덧붙여도 섞이지 않게 한 번에 쓴다
        f.write((b"\n" if needs_break else b"") + data)
    pending = _pending_rows()
    return {
        "ok": True,
        "summary": f"보완 목록에 한 줄 남겼어요. 처리 안 된 줄은 {pending}개예요. 학교·사람 이름이 없는지 확인해 주세요.",
        "path": str(path),
        "pending": pending,
    }


def _registered_tools() -> set[str]:
    server = _server
    if server is None:  # register를 거치지 않았으면(직접 불렀을 때) 모든 묶음을 임시 서버에 달아 본다
        from . import server as server_module
        server = FastMCP("p2s-probe")
        for module in server_module.MODULES:
            module.register(server)
    return {t.name for t in server._tool_manager.list_tools()}


def _read_usage() -> list[dict]:
    try:
        text = (paths.mcp_dir() / "usage.jsonl").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    entries = []
    for line in text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("tool"), str) and "ok" in e:
            entries.append(e)
    return entries


def _number(value) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def review_improvements() -> dict:
    """사용 기록과 보완 목록을 합쳐 점검 요약을 만들어요. 도구별 호출 수·실패율·평균 시간(calls), 느린 도구(slow),
    자주 실패한 도구(failing), 한 번도 안 쓰인 도구(unused), 처리 안 된 보완 줄 수(pending), 점검할 때가 됐는지(due),
    지금까지 본 작업 수(jobs_seen), 고칠 것 제안(suggestions)을 돌려줘요. 작업을 마무리할 때나 보완 목록이 5줄 쌓였을 때 부르세요.
    무엇을 고칠지는 사용자가 골라요."""
    entries = _read_usage()
    stats: dict[str, dict] = {}
    jobs = set()
    for e in entries:
        s = stats.setdefault(e["tool"], {"n": 0, "fail": 0, "sec": 0.0})
        s["n"] += 1
        s["fail"] += 0 if e.get("ok") else 1
        s["sec"] += _number(e.get("sec"))
        if e.get("job"):
            jobs.add(str(e["job"]))
    calls = {
        name: {"count": s["n"], "fail_rate": round(s["fail"] / s["n"], 2), "avg_sec": round(s["sec"] / s["n"], 2)}
        for name, s in sorted(stats.items())
    }
    slow = [n for n, c in calls.items() if c["avg_sec"] >= SLOW_SEC]
    failing = [n for n, c in calls.items() if c["count"] >= FAIL_MIN_CALLS and c["fail_rate"] >= FAIL_RATE]
    unused = sorted(_registered_tools() - set(calls))
    pending = _pending_rows()
    due = pending >= DUE_PENDING

    suggestions = []
    for n in failing:
        suggestions.append(f"{n}가 자주 실패해요({calls[n]['count']}번 중 {stats[n]['fail']}번). 원인을 같이 살펴볼까요?")
    for n in slow:
        suggestions.append(f"{n}가 오래 걸려요(평균 {calls[n]['avg_sec']:g}초). 줄일 방법을 찾아볼까요?")
    if pending:
        tail = " 점검할 때가 됐어요. 어느 것부터 도구로 올릴지 골라 주세요." if due else " 도구로 올릴 만한 게 있는지 볼까요?"
        suggestions.append(f"보완 목록에 처리 안 된 줄이 {pending}개 있어요.{tail}")
    if unused and len(jobs) >= 5:
        suggestions.append(f"작업 {len(jobs)}개 동안 한 번도 안 쓰인 도구가 {len(unused)}개예요. 기본 묶음에서 뺄까요? 지우지는 않아요.")
    return {
        "ok": True,
        "summary": f"도구 {len(calls)}종, 작업 {len(jobs)}개의 기록을 봤어요. 처리 안 된 보완 {pending}줄.",
        "calls": calls,
        "slow": slow,
        "failing": failing,
        "unused": unused,
        "pending": pending,
        "due": due,
        "jobs_seen": len(jobs),
        "suggestions": suggestions,
    }


def register(mcp: FastMCP) -> None:
    """보완 기록·점검 도구를 단다(묶음 core). 점검이 등록된 도구 목록을 볼 수 있게 서버를 받아 둔다."""
    global _server
    _server = mcp
    for name, fn in (("note_improvement", note_improvement), ("review_improvements", review_improvements)):
        wrapped = logged(name)(fn)
        wrapped.__name__ = name
        mcp.add_tool(wrapped, description=inspect.cleandoc(fn.__doc__))
