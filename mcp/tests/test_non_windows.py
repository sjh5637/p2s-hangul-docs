"""Windows가 아닌 컴퓨터(리눅스 서버 등)에서 돌 때.

한글은 Windows에만 있다. 서버는 켜지고, 한글이 필요한 도구는 실패 이유를 분명히 알리고,
나머지 검사(정적 검사·글 대조 등)는 그대로 돌아야 한다. Windows에서도 운영체제 판단 값을 바꿔 시험한다.
"""

import os
import shutil

import pytest

from p2s_mcp import com_lock, runner
from p2s_mcp.jobs import open_for_user
from p2s_mcp.tools_preview import preview_open
from p2s_mcp.tools_verify import hangul_convert, hangul_verify, verify_all


@pytest.fixture
def not_windows(monkeypatch):
    monkeypatch.setattr(com_lock, "IS_WINDOWS", False)
    monkeypatch.setattr(runner, "IS_WINDOWS", False)
    monkeypatch.delattr(os, "startfile", raising=False)


def test_hangul_tools_say_there_is_no_hangul(kit_tmp, sample_hwpx, not_windows):
    f = kit_tmp.job / "결과" / "시험_v1.hwpx"
    shutil.copy(sample_hwpx, f)
    r = hangul_verify(str(f))
    assert not r["ok"] and r["summary"] == com_lock.UNAVAILABLE_MESSAGE
    hwp = kit_tmp.job / "결과" / "시험.hwp"
    hwp.write_bytes(b"x")
    r = hangul_convert(str(hwp))
    assert not r["ok"] and r["summary"] == com_lock.UNAVAILABLE_MESSAGE


def test_verify_all_keeps_static_checks_and_marks_hangul_unchecked(kit_tmp, sample_hwpx, not_windows):
    f = kit_tmp.job / "결과" / "시험_v1.hwpx"
    shutil.copy(sample_hwpx, f)
    r = verify_all(str(f))
    report = r["report"]
    assert report["doctor"]["ok"]
    assert {"hangul", "render", "check_pdf"} <= set(report["not_run"])
    assert not r["ok"] and com_lock.UNAVAILABLE_MESSAGE in r["summary"] and "미확인" in r["summary"]


def test_child_env_adds_no_windows_folders(monkeypatch):
    monkeypatch.delenv("WINDIR", raising=False)
    monkeypatch.delenv("SYSTEMROOT", raising=False)
    monkeypatch.setattr(runner, "IS_WINDOWS", False)
    env = runner.child_env()
    assert "WINDIR" not in env and "SYSTEMROOT" not in env


def test_scripts_still_run(kit_tmp, not_windows):
    s = kit_tmp.runtime / "hello.py"
    s.write_text("print('안녕')", encoding="utf-8")
    run = runner.run_script(s)
    assert run.ok and run.stdout.strip() == "안녕"


def test_open_for_user_says_there_is_no_screen(kit_tmp, not_windows):
    f = kit_tmp.job / "결과" / "가·나_v1.hwpx"
    f.write_bytes(b"x")
    r = open_for_user(str(f))
    assert not r["ok"] and "화면" in r["summary"] and str(f) in r["summary"]
    assert not (kit_tmp.runtime / "mcp" / "open").exists()  # 열 수 없으면 사본도 만들지 않는다


def test_preview_open_says_there_is_no_screen(kit_tmp, not_windows):
    r = preview_open("01")
    assert not r["ok"] and "화면" in r["summary"]


@pytest.mark.skipif(os.name == "nt", reason="Windows 밖의 잠금(fcntl)은 그 운영체제에서만 시험한다")
def test_lock_is_exclusive_outside_windows(kit_tmp):
    with com_lock.hangul_lock():
        with pytest.raises(com_lock.HangulBusy):
            with com_lock.hangul_lock():
                pass
    with com_lock.hangul_lock():
        pass


@pytest.mark.skipif(os.name == "nt", reason="Windows 밖의 프로세스 트리 끊기는 그 운영체제에서만 시험한다")
def test_timeout_kills_the_script_outside_windows(kit_tmp):
    s = kit_tmp.runtime / "slow.py"
    s.write_text("import time\ntime.sleep(60)", encoding="utf-8")
    run = runner.run_script(s, timeout=2)
    assert run.timed_out and not run.ok and run.seconds < 30
