"""한글 잠금, 사용 기록, 결과 모양 시험."""

import inspect
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from conftest import write_script
from p2s_mcp import paths, runner, usage_log
from p2s_mcp.com_lock import HangulBusy, hangul_lock
from p2s_mcp.guards import GuardError
from p2s_mcp.results import from_run, logged, sha12
from p2s_mcp.runner import RunResult
from p2s_mcp.usage_log import log_call

HOLD_LOCK_SRC = """
import sys, time
from pathlib import Path
from p2s_mcp.com_lock import hangul_lock
with hangul_lock():
    Path(sys.argv[1]).write_text("ready", encoding="utf-8")
    time.sleep(30)
"""


def _last_line() -> dict:
    text = (paths.mcp_dir() / "usage.jsonl").read_text(encoding="utf-8")
    return json.loads(text.splitlines()[-1])


def test_lock_busy_from_other_process(kit_tmp):
    script = write_script(kit_tmp.temp / "helper", HOLD_LOCK_SRC)
    marker = kit_tmp.temp / "ready.txt"
    holder = subprocess.Popen([sys.executable, "-X", "utf8", str(script), str(marker)],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + 20
        while not marker.exists() and time.time() < deadline:
            assert holder.poll() is None, "도우미가 잠금을 잡기 전에 끝났어요"
            time.sleep(0.1)
        assert marker.exists()
        with pytest.raises(HangulBusy) as info:
            with hangul_lock():
                pass
        assert str(info.value) == "다른 한글 작업이 돌고 있어요. 끝난 뒤 다시 불러 주세요"
    finally:
        runner._kill_tree(holder)  # venv의 python.exe는 진짜 파이썬을 자식으로 띄우므로 트리째 끊는다
        holder.kill()
        holder.wait()
    with hangul_lock():  # 프로세스가 죽으면 풀린다
        pass


def test_lock_released_after_exception(kit_tmp):
    with pytest.raises(ValueError):
        with hangul_lock():
            raise ValueError
    with hangul_lock():
        pass


def test_usage_log_has_no_file_names(kit_tmp):
    log_call("hwpx_doctor", True, 0.5, None, "04_예시 평가 2학기 정리")
    line = _last_line()
    assert line["job"] == "04" and "예시 평가" not in json.dumps(line, ensure_ascii=False)
    assert set(line) == {"ts", "tool", "ok", "sec", "err", "job"}
    assert line["tool"] == "hwpx_doctor" and line["ok"] is True and line["err"] is None and line["sec"] == 0.5
    assert "T" in line["ts"] and len(line["ts"]) == 19  # 초까지의 ISO-8601 지역 시각


def test_usage_log_job_without_number_is_none(kit_tmp):
    log_call("t", False, 1.234, "guard", "이름만 있는 작업")
    line = _last_line()
    assert line["job"] is None and line["sec"] == 1.23 and line["err"] == "guard"


def test_logged_turns_guard_error_into_result(kit_tmp):
    @logged("t")
    def f(file):
        raise GuardError("원본 폴더에는 쓰지 않아요")

    assert f(str(kit_tmp.job / "원본" / "a")) == {"ok": False, "summary": "원본 폴더에는 쓰지 않아요"}
    line = _last_line()
    assert line["tool"] == "t" and line["ok"] is False and line["err"] == "guard" and line["job"] == "01"


def test_logged_maps_other_handled_errors(kit_tmp):
    @logged("t")
    def busy():
        raise HangulBusy("바빠요")

    @logged("t")
    def missing():
        raise FileNotFoundError("없어요")

    @logged("t")
    def bad():
        raise ValueError("틀렸어요")

    assert busy() == {"ok": False, "summary": "바빠요"}
    assert _last_line()["err"] == "busy"
    assert missing() == {"ok": False, "summary": "없어요"}
    assert _last_line()["err"] == "missing"
    assert bad() == {"ok": False, "summary": "틀렸어요"}
    assert _last_line()["err"] == "ValueError"


def test_logged_reraises_and_logs_unexpected(kit_tmp):
    @logged("t")
    def f():
        raise RuntimeError("뜻밖")

    with pytest.raises(RuntimeError):
        f()
    line = _last_line()
    assert line["ok"] is False and line["err"] == "RuntimeError"


def test_logged_success_passes_value_and_logs_job(kit_tmp):
    @logged("t")
    def f(n, file=None):
        return {"ok": True, "n": n}

    assert f(3, file=str(kit_tmp.job / "결과" / "x.hwpx")) == {"ok": True, "n": 3}
    line = _last_line()
    assert line["ok"] is True and line["err"] is None and line["job"] == "01"


def test_logged_first_path_like_arg_only(kit_tmp):
    @logged("t")
    def f(mode, file):
        return {"ok": True}

    f("fast", str(kit_tmp.job / "원본" / "a.hwpx"))
    assert _last_line()["job"] == "01"
    f("fast", "plainword")
    assert _last_line()["job"] is None


def test_logged_job_lookup_failure_is_ignored(kit_tmp, monkeypatch):
    def boom(path):
        raise OSError("exotic")

    monkeypatch.setattr(paths, "job_of", boom)

    @logged("t")
    def f(file):
        return {"ok": True}

    assert f("C:/x/y.hwpx") == {"ok": True}
    assert _last_line()["job"] is None


def test_logged_survives_broken_log_location(kit_tmp, monkeypatch):
    def boom(*a, **k):
        raise OSError("disk")

    monkeypatch.setattr(usage_log, "log_call", boom)

    @logged("t")
    def f():
        return {"ok": True}

    @logged("t")
    def g():
        raise GuardError("막혔어요")

    assert f() == {"ok": True}
    assert g() == {"ok": False, "summary": "막혔어요"}


def test_logged_preserves_signature_and_doc(kit_tmp):
    def original(file: str, pages: int = 3, *, mode: str = "a") -> dict:
        """원래 설명이에요."""
        return {}

    wrapped = logged("t")(original)
    assert inspect.signature(wrapped) == inspect.signature(original)
    assert wrapped.__doc__ == "원래 설명이에요."
    assert wrapped.__name__ == "original"


def _run(**kw) -> RunResult:
    base = dict(ok=True, code=0, stdout="출력", stderr="", seconds=1.5, timed_out=False, violations=[])
    base.update(kw)
    return RunResult(**base)


def test_sha12(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"abc")
    assert sha12(f) == "ba7816bf8f01"


def test_from_run_ok(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"abc")
    r = from_run(_run(), "끝났어요", [f, tmp_path / "없는.txt"], pages=2)
    assert r == {"ok": True, "summary": "끝났어요", "warnings": [],
                 "outputs": [{"path": str(f.absolute()), "sha12": "ba7816bf8f01"}],
                 "stdout": "출력", "seconds": 1.5, "pages": 2}
    assert "stderr" not in r


def test_from_run_failure_and_warnings(tmp_path):
    r = from_run(_run(ok=False, code=1, stderr="오류", violations=["원본이 바뀌었어요"]), "실패했어요")
    assert r["ok"] is False and r["stderr"] == "오류" and r["stdout"] == "출력"
    assert r["warnings"] == ["원본이 바뀌었어요"] and r["summary"] == "⚠ 실패했어요"
    assert r["outputs"] == []


def test_from_run_notices_warn_but_keep_success():
    notice = "실행하는 동안 바뀐 파일이 있어요. 직접 저장했을 수 있어요: a.hwpx"
    r = from_run(_run(notices=[notice]), "끝났어요")
    assert r["ok"] is True and r["warnings"] == [notice] and r["summary"] == "⚠ 끝났어요"
    r = from_run(_run(ok=False, code=1, violations=["원본이 바뀌었어요"], notices=[notice]), "실패했어요")
    assert r["warnings"] == ["원본이 바뀌었어요", notice]


def test_logged_async_tool(kit_tmp):
    import asyncio

    async def original(file: str, pages: int = 3) -> dict:
        """비동기 설명이에요."""
        await asyncio.sleep(0.2)
        raise GuardError("원본 폴더에는 쓰지 않아요")

    wrapped = logged("t")(original)
    assert inspect.iscoroutinefunction(wrapped)
    assert inspect.signature(wrapped) == inspect.signature(original)
    assert wrapped.__doc__ == "비동기 설명이에요."
    assert asyncio.run(wrapped(str(kit_tmp.job / "원본" / "a"))) == {"ok": False, "summary": "원본 폴더에는 쓰지 않아요"}
    line = _last_line()
    assert line["ok"] is False and line["err"] == "guard" and line["job"] == "01" and line["sec"] >= 0.15


def test_logged_async_success_and_unexpected(kit_tmp):
    import asyncio

    @logged("t")
    async def good():
        await asyncio.sleep(0.1)
        return {"ok": True}

    @logged("t")
    async def bad():
        raise RuntimeError("뜻밖")

    assert asyncio.run(good()) == {"ok": True}
    line = _last_line()
    assert line["ok"] is True and line["sec"] >= 0.05
    with pytest.raises(RuntimeError):
        asyncio.run(bad())
    assert _last_line()["err"] == "RuntimeError"
