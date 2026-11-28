"""사용 기록. 파일 이름·내용·경로는 남기지 않는다(도구 이름, 성공 여부, 걸린 시간, 오류 종류, 작업 번호만)."""

import json
import re
from datetime import datetime

from . import paths


def _job_number(job: str | None) -> str | None:
    m = re.match(r"\d+", job or "")
    return m.group(0) if m else None


def log_call(tool: str, ok: bool, seconds: float, error_kind: str | None, job: str | None) -> None:
    """usage.jsonl에 한 줄을 더한다. job은 작업 폴더 이름의 앞 번호만 남긴다."""
    line = {
        "ts": datetime.now().astimezone().replace(tzinfo=None).isoformat(timespec="seconds"),
        "tool": tool,
        "ok": ok,
        "sec": round(seconds, 2),
        "err": error_kind,
        "job": _job_number(job),
    }
    with open(paths.mcp_dir() / "usage.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
