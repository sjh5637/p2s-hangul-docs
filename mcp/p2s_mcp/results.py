"""도구 결과의 공통 모양과 도구 감싸개(logged)."""

import functools
import hashlib
import inspect
import os
import time
from pathlib import Path
from typing import Callable, Sequence

from . import paths, usage_log
from .com_lock import HangulBusy, HangulUnavailable
from .guards import GuardError
from .runner import RunResult

# logged가 결과로 바꿔 주는 오류와 사용 기록의 err 값. 그 밖의 예외는 그대로 올리고 클래스 이름을 남긴다.
_HANDLED = (
    (GuardError, "guard"),
    (HangulBusy, "busy"),
    (HangulUnavailable, "no_hangul"),
    (FileNotFoundError, "missing"),
    (ValueError, "ValueError"),
)


def sha12(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def from_run(run: RunResult, summary: str, outputs: Sequence[Path] = (), **extra) -> dict:
    """경고에는 위반(실패)과 알림(실행하는 동안 바뀐 다른 파일)을 함께 싣고 요약 앞에 ⚠를 붙인다. ok는 run.ok 그대로다."""
    warnings = [*run.violations, *run.notices]
    found = []
    for p in outputs:
        p = Path(p)
        if p.is_file():
            found.append({"path": os.path.abspath(p), "sha12": sha12(p)})
    result = {
        "ok": run.ok,
        "summary": ("⚠ " + summary) if warnings else summary,
        "warnings": warnings,
        "outputs": found,
        "stdout": run.stdout or "",
    }
    if not run.ok:
        result["stderr"] = run.stderr or ""
    result["seconds"] = run.seconds
    result.update(extra)
    return result


def _looks_like_path(value) -> bool:
    if not isinstance(value, (str, os.PathLike)):
        return False
    try:
        text = os.fspath(value)
    except TypeError:
        return False
    if not isinstance(text, str):
        return False
    return "\\" in text or "/" in text or bool(Path(text).suffix)


def _job_from_args(args, kwargs) -> str | None:
    """인자 중 첫 경로 모양 값이 든 작업 폴더 이름. 못 찾거나 조회가 실패하면 None."""
    for value in (*args, *kwargs.values()):
        if _looks_like_path(value):
            try:
                return paths.job_of(Path(os.fspath(value)))
            except Exception:
                return None
    return None


def _safe_log(tool, ok, seconds, kind, args, kwargs) -> None:
    try:
        usage_log.log_call(tool, ok, seconds, kind, _job_from_args(args, kwargs))
    except Exception:
        pass  # 기록이 안 돼도 도구는 멀쩡해야 한다


def logged(tool: str) -> Callable:
    """도구 함수 감싸개. 걸린 시간과 결과를 사용 기록에 남기고, 사용자에게 보여 줄 오류는 결과로 바꾼다."""
    def on_error(e: BaseException, start: float, args, kwargs) -> dict:
        """보여 줄 오류는 결과로 돌려주고, 그 밖의 예외는 기록한 뒤 그대로 올린다."""
        if isinstance(e, _HANDLED_TYPES):
            kind = next(k for t, k in _HANDLED if isinstance(e, t))
            _safe_log(tool, False, time.monotonic() - start, kind, args, kwargs)
            return {"ok": False, "summary": str(e)}
        _safe_log(tool, False, time.monotonic() - start, type(e).__name__, args, kwargs)
        raise e

    def on_done(result, start: float, args, kwargs):
        ok = result.get("ok", True) if isinstance(result, dict) else True
        _safe_log(tool, bool(ok), time.monotonic() - start, None, args, kwargs)
        return result

    def decorate(fn: Callable) -> Callable:
        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def wrapper(*args, **kwargs):
                start = time.monotonic()
                try:
                    result = await fn(*args, **kwargs)
                except BaseException as e:
                    return on_error(e, start, args, kwargs)
                return on_done(result, start, args, kwargs)
        else:
            @functools.wraps(fn)
            def wrapper(*args, **kwargs):
                start = time.monotonic()
                try:
                    result = fn(*args, **kwargs)
                except BaseException as e:
                    return on_error(e, start, args, kwargs)
                return on_done(result, start, args, kwargs)
        return wrapper
    return decorate


_HANDLED_TYPES = tuple(t for t, _ in _HANDLED)
