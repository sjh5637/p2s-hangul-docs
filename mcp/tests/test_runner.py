"""공통 실행 통로(runner.run_script) 시험. 시험마다 작은 스크립트를 써서 돌린다."""

import ctypes
import os
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

import pytest

from conftest import write_script
from p2s_mcp import runner
from p2s_mcp.runner import run_script

# 실제 작업/ 폴더를 대조하지 않도록 모든 시험이 kit_tmp(임시 작업 폴더)를 쓴다
pytestmark = pytest.mark.usefixtures("kit_tmp")


def _policy_files(kit_tmp) -> list[Path]:
    d = kit_tmp.runtime / "mcp" / "policy"
    return list(d.iterdir()) if d.is_dir() else []


def _alive(pid: int) -> bool:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        return k.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT: 아직 돈다
    finally:
        k.CloseHandle(h)


def _kill(pid: int) -> None:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                   stdin=subprocess.DEVNULL)


# ---- 계획서의 시험 ----

def test_new_output_ok(kit_tmp, tmp_path):
    out = kit_tmp.job / "결과" / "새 파일·1.txt"
    s = write_script(tmp_path, f"open(r'{out}','w',encoding='utf-8').write('가')")
    r = run_script(s, outputs=[out])
    assert r.ok and out.read_text(encoding="utf-8") == "가"


def test_block_original_write(kit_tmp, tmp_path):
    target = kit_tmp.job / "원본" / "x.txt"
    s = write_script(tmp_path, f"open(r'{target}','w').write('x')")
    r = run_script(s)
    assert not r.ok and any("원본" in v for v in r.violations)
    assert not target.exists()


def test_block_overwrite_existing(kit_tmp, tmp_path):
    f = kit_tmp.job / "결과" / "a.txt"
    f.write_text("old")
    r = run_script(write_script(tmp_path, f"open(r'{f}','w').write('new')"))
    assert not r.ok and f.read_text() == "old"


def test_rewrite_own_new_file_ok(kit_tmp, tmp_path):
    out = kit_tmp.job / "결과" / "b.txt"
    s = write_script(tmp_path, f"p=r'{out}'\nopen(p,'w').write('1')\nopen(p,'a').write('2')")
    assert run_script(s, outputs=[out]).ok


def test_child_process_change_caught_by_snapshot(kit_tmp, tmp_path):
    """이번 실행에 넘긴 원본 파일을 손자 프로세스가 바꾸면(감시가 못 본다) 전후 대조가 실패로 잡는다."""
    f = kit_tmp.job / "원본" / "양식.txt"
    f.write_text("a")
    # 손자에게 넘기는 글도 r"…"로 써야 C:\Users 의 \U가 풀리지 않는다
    code = f"import subprocess,sys\nsubprocess.run([sys.executable,'-c',r\"open(r'{f}','w').write('b')\"])"
    r = run_script(write_script(tmp_path, code), [str(f)])
    assert not r.ok and any("원본 파일이 바뀌었어요" in v for v in r.violations)
    assert r.notices == []


def test_timeout(tmp_path):
    r = run_script(write_script(tmp_path, "import time; time.sleep(30)"), timeout=2)
    assert r.timed_out and not r.ok


def test_cp949_and_long_output(tmp_path):
    code = "import sys; sys.stdout.buffer.write('한글'.encode('cp949')); print('x'*100000)"
    r = run_script(write_script(tmp_path, code))
    assert r.ok and len(r.stdout) < 25000 and "줄임" in r.stdout


def test_script_edit_applies_next_call(tmp_path):  # 스크립트를 고치면 다음 호출부터 반영
    s = write_script(tmp_path, "print('처음')")
    assert run_script(s).stdout.strip() == "처음"
    s.write_text("print('고침')", encoding="utf-8")
    assert run_script(s).stdout.strip() == "고침"


# ---- 더 본 것 ----

def test_trim_keeps_head_and_tail_exactly(tmp_path):
    r = run_script(write_script(tmp_path, "print('x' * 30000)"))
    # 출력은 'x' 3만 자 + 줄바꿈 = 30001자
    assert r.stdout == "x" * 10000 + "…(10001자 줄임)…" + "x" * 9999 + "\n"


def test_trimmed_stdout_kept_whole_in_file(kit_tmp, tmp_path):
    code = "for i in range(3000):\n    print(f'{i}번째 줄·가나다')"
    r = run_script(write_script(tmp_path, code))
    expected = "".join(f"{i}번째 줄·가나다\n" for i in range(3000))
    assert "줄임" in r.stdout and "1500번째 줄" not in r.stdout  # 가운데는 잘렸다
    out = Path(r.stdout_file)
    assert out.parent == kit_tmp.runtime / "mcp" / "out" and out.suffix == ".txt"
    assert out.read_text(encoding="utf-8") == expected and runner.full_stdout(r) == expected
    short = run_script(write_script(tmp_path, "print('짧음')", name="short.py"))
    assert short.stdout_file is None and runner.full_stdout(short) == "짧음\n"


def test_guard_line_kept_even_when_stderr_is_trimmed(kit_tmp, tmp_path):
    target = kit_tmp.job / "원본" / "x.txt"
    code = ("import sys\n"
            "sys.stderr.write('a' * 15000 + '\\n')\n"
            f"try:\n    open(r'{target}', 'w')\nexcept PermissionError:\n    pass\n"
            "sys.stderr.write('b' * 15000 + '\\n')\n")
    r = run_script(write_script(tmp_path, code))
    assert "줄임" in r.stderr and "P2S-GUARD" not in r.stderr  # 가운데는 잘렸다
    assert r.violations == [f"P2S-GUARD 원본 폴더 쓰기 거절: {target}"]


def test_caught_refusal_still_reported(kit_tmp, tmp_path):
    target = kit_tmp.job / "원본" / "x.txt"
    code = f"try:\n    open(r'{target}', 'w')\nexcept PermissionError:\n    pass\nprint('계속')"
    r = run_script(write_script(tmp_path, code))
    assert r.code == 0 and r.stdout.strip() == "계속"
    assert not r.ok and r.violations == [f"P2S-GUARD 원본 폴더 쓰기 거절: {target}"]
    assert not target.exists()


def test_uncaught_refusal_reported_once(kit_tmp, tmp_path):
    f = kit_tmp.job / "결과" / "a.txt"
    f.write_text("old")
    r = run_script(write_script(tmp_path, f"open(r'{f}', 'w')"))
    assert r.code == 1 and "PermissionError" in r.stderr
    assert r.violations == [f"P2S-GUARD 이미 있는 파일 덮어쓰기 거절: {f}"]


def test_replace_and_remove_existing_blocked(kit_tmp, tmp_path):
    f = kit_tmp.job / "결과" / "a.txt"
    f.write_text("old")
    new = kit_tmp.job / "결과" / "새.tmp"
    code = (
        "import os\n"
        f"f, new = r'{f}', r'{new}'\n"
        "open(new, 'w').write('new')\n"
        "for step, call in (('바꿔치기', lambda: os.replace(new, f)), ('지우기', lambda: os.remove(f)),\n"
        "                   ('이름 바꾸기', lambda: os.rename(f, f + '.bak'))):\n"
        "    try:\n        call()\n    except PermissionError:\n        print(step, '막힘')\n"
        "os.remove(new)\n")  # 스스로 만든 파일은 지울 수 있다
    r = run_script(write_script(tmp_path, code))
    assert r.stdout.splitlines() == ["바꿔치기 막힘", "지우기 막힘", "이름 바꾸기 막힘"]
    assert f.read_text() == "old" and not new.exists()
    assert not r.ok and r.violations == [f"P2S-GUARD 이미 있는 파일 덮어쓰기 거절: {f}"]  # 같은 말은 한 번만


def test_folder_rules(kit_tmp, tmp_path):
    old = kit_tmp.job / "결과" / "있던 폴더"
    old.mkdir()
    (old / "a.txt").write_text("a")
    fresh = kit_tmp.job / "결과" / "새 폴더" / "깊은 곳"
    in_original = kit_tmp.job / "원본" / "새 폴더"
    code = (
        "import os, shutil\n"
        f"old, fresh, orig = r'{old}', r'{fresh}', r'{in_original}'\n"
        "os.makedirs(fresh)\n"
        "open(os.path.join(fresh, 'b.txt'), 'w').write('b')\n"
        "shutil.rmtree(os.path.dirname(fresh))\n"  # 스스로 만든 폴더는 통째로 지울 수 있다
        "os.makedirs(os.path.dirname(fresh), exist_ok=True)\n"
        "os.makedirs(os.path.dirname(fresh), exist_ok=True)\n"  # 이미 있으면 그냥 넘어간다
        "for step, call in (('원본에 폴더', lambda: os.mkdir(orig)), ('있던 폴더 지우기', lambda: shutil.rmtree(old))):\n"
        "    try:\n        call()\n    except PermissionError:\n        print(step, '막힘')\n")
    r = run_script(write_script(tmp_path, code))
    assert r.stdout.splitlines() == ["원본에 폴더 막힘", "있던 폴더 지우기 막힘"], r.stderr
    assert not in_original.exists() and (old / "a.txt").is_file()
    assert fresh.parent.is_dir() and not fresh.exists()
    assert len(r.violations) == 2


def test_devnull_and_child_temp_allowed(kit_tmp, tmp_path):
    new_in_system_temp = kit_tmp.temp / "새 임시.txt"
    code = (
        "import os, subprocess, sys, tempfile\n"
        "subprocess.run([sys.executable, '-c', 'pass'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)\n"
        "with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:\n    f.write('1')\n"
        "open(f.name, 'w').write('2')\n"
        "os.remove(f.name)\n"
        "with tempfile.TemporaryDirectory() as d:\n    open(os.path.join(d, 'a'), 'w').write('a')\n"
        "print(tempfile.gettempdir())\n"
        # 시스템 임시 폴더에 새로 만든 파일은 이번 실행이 만든 것이라 다시 써도 된다
        f"p = r'{new_in_system_temp}'\nopen(p, 'w').write('1')\nopen(p, 'w').write('2')\nos.remove(p)\n")
    r = run_script(write_script(tmp_path, code))
    assert r.ok, (r.stderr, r.violations)
    child_temp = Path(r.stdout.strip())
    assert child_temp.parent == kit_tmp.runtime / "mcp" / "tmp"  # 하위 프로세스의 TEMP는 이번 실행 전용 폴더


def test_existing_file_in_system_temp_refused(kit_tmp, tmp_path):
    existing_temp = kit_tmp.temp / "있던 임시.txt"  # kit_tmp가 시스템 임시 폴더를 이곳으로 바꿔 둔다
    existing_temp.write_text("old")
    code = ("import os\n"
            f"p = r'{existing_temp}'\n"
            "for step, call in (('덮어쓰기', lambda: open(p, 'w')), ('지우기', lambda: os.remove(p))):\n"
            "    try:\n        call()\n    except PermissionError:\n        print(step, '막힘')\n")
    r = run_script(write_script(tmp_path, code))
    assert r.stdout.splitlines() == ["덮어쓰기 막힘", "지우기 막힘"], r.stderr
    assert not r.ok and r.violations == [f"P2S-GUARD 이미 있는 파일 덮어쓰기 거절: {existing_temp}"]
    assert existing_temp.read_text() == "old"


def test_existing_temp_arg_change_is_reported(kit_tmp, tmp_path):
    arg = kit_tmp.temp / "인자.txt"
    arg.write_text("a")
    code = "import subprocess,sys\nsubprocess.run([sys.executable,'-c',\"import sys; open(sys.argv[1],'w').write('bb')\", sys.argv[1]])"
    r = run_script(write_script(tmp_path, code), [str(arg)])
    assert not r.ok and r.violations == [f"기존 파일이 바뀌었어요: {arg}"]


def test_run_temp_folder_removed_after_run(kit_tmp, tmp_path):
    code = "import os, tempfile\nd = tempfile.gettempdir()\nopen(os.path.join(d, '남김.txt'), 'w').write('x')\nprint(d)"
    r = run_script(write_script(tmp_path, code))
    assert r.ok, (r.stderr, r.violations)
    assert not Path(r.stdout.strip()).exists()
    assert list((kit_tmp.runtime / "mcp" / "tmp").iterdir()) == []


def test_existing_output_is_not_overwritten(kit_tmp, tmp_path):
    f = kit_tmp.job / "결과" / "있던 출력.txt"
    f.write_text("old", encoding="utf-8")
    r = run_script(write_script(tmp_path, f"open(r'{f}', 'w', encoding='utf-8').write('덮어씀')"), outputs=[f])
    assert not r.ok and f.read_text(encoding="utf-8") == "old"
    assert r.violations == [f"P2S-GUARD 이미 있는 파일 덮어쓰기 거절: {f}"]


def test_existing_output_changed_by_grandchild_is_reported(kit_tmp, tmp_path):
    f = kit_tmp.job / "결과" / "있던 출력.txt"
    f.write_text("a")
    code = f"import subprocess,sys\nsubprocess.run([sys.executable,'-c',r\"open(r'{f}','w').write('bb')\"])"
    r = run_script(write_script(tmp_path, code), outputs=[f])
    assert not r.ok and r.violations == [f"기존 파일이 바뀌었어요: {f}"]


def test_owned_dir_allows_overwrite(kit_tmp, tmp_path):
    work = kit_tmp.job / "결과" / "도구 작업 폴더"
    work.mkdir()
    f = work / "a.txt"
    f.write_text("old")
    r = run_script(write_script(tmp_path, f"open(r'{f}', 'w').write('new')"), owned_dirs=[work])
    assert r.ok, (r.stderr, r.violations)  # 맡긴 폴더 안의 변화는 전후 대조에서도 문제 삼지 않는다
    assert f.read_text() == "new"


def test_child_judges_original_like_server(kit_tmp, tmp_path):
    """하위 프로세스도 guards.is_in_original로 판단한다: 아직 없는 원본, .., 대소문자."""
    new_job = kit_tmp.jobs / "02_새 작업"  # 원본 폴더가 아직 없다
    sneaky = str(kit_tmp.job / "결과" / ".." / "원본" / "y.txt").upper()
    code = (
        "import os\n"
        f"new_job, sneaky = r'{new_job}', r'{sneaky}'\n"
        "for step, call in (('없는 원본', lambda: os.makedirs(os.path.join(new_job, '원본', '하위'))),\n"
        "                   ('돌아가는 길', lambda: open(sneaky, 'w'))):\n"
        "    try:\n        call()\n    except PermissionError:\n        print(step, '막힘')\n")
    r = run_script(write_script(tmp_path, code))
    assert r.stdout.splitlines() == ["없는 원본 막힘", "돌아가는 길 막힘"], r.stderr
    assert not (new_job / "원본").exists() and not (kit_tmp.job / "원본" / "y.txt").exists()
    assert not r.ok and len(r.violations) == 2


def test_owned_dir_does_not_open_original(kit_tmp, tmp_path):
    target = kit_tmp.job / "원본" / "x.txt"
    r = run_script(write_script(tmp_path, f"open(r'{target}', 'w')"), owned_dirs=[kit_tmp.job])
    assert not r.ok and not target.exists()


def test_new_file_in_original_during_run_is_notice(kit_tmp, tmp_path):
    """원본 폴더에 새 파일이 생긴 것은 이번 실행의 입력이 아니다. 사용자가 원본을 넣었을 수 있어 실패로 보지 않고 알린다."""
    target = kit_tmp.job / "원본" / "몰래.txt"
    code = f"import subprocess,sys\nsubprocess.run([sys.executable,'-c',r\"open(r'{target}','w').write('b')\"])"
    r = run_script(write_script(tmp_path, code))
    assert r.ok and r.violations == []
    assert r.notices == [f"{runner.NOTICE}: {target} (원본 폴더에 새로 생겼어요)"]


def test_existing_original_file_changed_during_run_is_violation(kit_tmp, tmp_path):
    """원본 폴더에 있던 파일이 실행하는 동안 바뀌거나 지워지면 넘긴 파일이 아니어도 실패다.
    원본은 아무도 고치지 않으므로 사용자 저장으로 보지 않는다(새 파일만 알림)."""
    changed = kit_tmp.job / "원본" / "양식.hwpx"
    removed = kit_tmp.job / "원본" / "지난해.hwpx"
    changed.write_bytes(b"a")
    removed.write_bytes(b"a")
    code = ("import subprocess,sys\n"
            f"subprocess.run([sys.executable,'-c',r\"open(r'{changed}','w').write('bb')\"])\n"
            f"subprocess.run([sys.executable,'-c',r\"import os; os.remove(r'{removed}')\"])\n")
    r = run_script(write_script(tmp_path, code))
    assert changed.read_text() == "bb" and not removed.exists()
    assert not r.ok and r.notices == []
    assert sorted(r.violations) == sorted([f"원본 파일이 바뀌었어요: {changed}",
                                           f"원본 파일이 바뀌었어요: {removed} (지워졌어요)"])


def test_unrelated_existing_file_change_is_notice(kit_tmp, tmp_path):
    f = kit_tmp.job / "결과" / "a.txt"
    f.write_text("a")
    code = f"import subprocess,sys\nsubprocess.run([sys.executable,'-c',r\"open(r'{f}','w').write('bb')\"])"
    r = run_script(write_script(tmp_path, code))
    assert r.ok and r.violations == [] and r.notices == [f"{runner.NOTICE}: {f}"]


def test_grandchild_change_of_own_arg_file_is_violation(kit_tmp, tmp_path):
    f = kit_tmp.job / "결과" / "입력.txt"
    f.write_text("a")
    code = "import subprocess,sys\nsubprocess.run([sys.executable,'-c',\"import sys; open(sys.argv[1],'w').write('bb')\", sys.argv[1]])"
    r = run_script(write_script(tmp_path, code), [str(f)])
    assert not r.ok and r.violations == [f"기존 파일이 바뀌었어요: {f}"] and r.notices == []


def test_user_save_in_other_job_during_run_is_notice(kit_tmp, tmp_path):
    """스크립트가 도는 동안 사용자가 다른 작업의 파일을 한글로 저장했다. 실행은 성공이고, 바뀐 파일만 알린다."""
    other = kit_tmp.jobs / "02_다른 작업" / "결과" / "계획서_v3.hwpx"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"old")
    removed = kit_tmp.job / "참고" / "지울 메모.txt"
    removed.write_text("x")
    started, done = tmp_path / "시작.flag", tmp_path / "끝.flag"
    code = ("import os, sys, time\n"
            "open(sys.argv[1], 'w').write('1')\n"  # 새 파일은 써도 된다
            "for _ in range(600):\n    if os.path.exists(sys.argv[2]):\n        break\n    time.sleep(0.05)\n"
            "print('끝')\n")

    def user():
        for _ in range(600):
            if started.exists():
                break
            time.sleep(0.05)
        other.write_bytes(b"saved by user")
        removed.unlink()
        done.write_text("1")

    helper = threading.Thread(target=user)
    helper.start()
    try:
        r = run_script(write_script(tmp_path, code), [str(started), str(done)], timeout=60)
    finally:
        helper.join()
    assert r.ok and r.code == 0 and r.stdout.strip() == "끝" and r.violations == []
    assert sorted(r.notices) == sorted([f"{runner.NOTICE}: {other}", f"{runner.NOTICE}: {removed} (지워졌어요)"])


def test_existing_arg_file_outside_jobs_is_compared(kit_tmp, tmp_path):
    outside = tmp_path / "제출 폴더" / "제출.txt"
    outside.parent.mkdir()
    outside.write_text("a")
    code = "import subprocess,sys\nsubprocess.run([sys.executable,'-c',\"import sys; open(sys.argv[1],'w').write('bb')\", sys.argv[1]])"
    r = run_script(write_script(tmp_path, code), [str(outside)])
    assert not r.ok and r.violations == [f"기존 파일이 바뀌었어요: {outside}"]


def test_args_stdin_cwd_and_exit_code(kit_tmp, tmp_path):
    work = tmp_path / "일터"
    work.mkdir()
    code = ("import os, sys\n"
            "print(sys.argv[1:])\nprint(sys.stdin.read())\nprint(os.getcwd())\nprint(__name__)\n"
            "sys.exit(3)\n")
    r = run_script(write_script(tmp_path, code), ["가 나", "--x"], cwd=work, stdin="입력 글")
    assert r.code == 3 and not r.ok and not r.timed_out and r.violations == []
    lines = r.stdout.splitlines()
    assert lines[0] == str(["가 나", "--x"]) and lines[1] == "입력 글" and lines[3] == "__main__"
    assert os.path.samefile(lines[2], work)


def test_stdin_is_empty_by_default(tmp_path):
    r = run_script(write_script(tmp_path, "import sys\nprint(repr(sys.stdin.read()))"))
    assert r.ok and r.stdout.strip() == "''"


def test_child_env_and_import_paths(kit_tmp, tmp_path, monkeypatch):
    monkeypatch.delenv("WINDIR", raising=False)  # 환경 변수를 줄여 넘기는 MCP 클라이언트 흉내
    monkeypatch.delenv("SYSTEMROOT", raising=False)
    extra = tmp_path / "더할 곳"
    write_script(extra, "WHO = 'extra'", "extra_mod.py")
    folder = tmp_path / "스크립트"
    write_script(folder, "WHO = 'kit'", "paths.py")  # p2s_mcp/paths.py 와 이름이 같다
    code = ("import os, extra_mod, paths\n"
            "e = os.environ\n"
            "print(paths.WHO, extra_mod.WHO, bool(e.get('WINDIR')), bool(e.get('SYSTEMROOT')),\n"
            "      e.get('PYTHONIOENCODING'), e.get('PYTHONUTF8'))\n")
    r = run_script(write_script(folder, code), extra_paths=[extra])
    assert r.ok, r.stderr
    assert r.stdout.split() == ["kit", "extra", "True", "True", "utf-8", "1"]


def test_policy_file_exists_only_during_run(kit_tmp, tmp_path):
    policy_dir = kit_tmp.runtime / "mcp" / "policy"
    r = run_script(write_script(tmp_path, f"import os\nprint(len(os.listdir(r'{policy_dir}')))"))
    assert r.ok and r.stdout.strip() == "1"
    assert _policy_files(kit_tmp) == []


def test_odd_paths_do_not_crash(kit_tmp, tmp_path):
    s = write_script(tmp_path, "print('됨')")
    r = run_script(s, outputs=["상대/경로.txt", "", "\\\\?\\GLOBALROOT\\Device\\x", "a\0b"],
                   owned_dirs=["", "상대 폴더", "\\\\?\\Volume{00000000-0000-0000-0000-000000000000}\\"])
    assert r.ok and r.stdout.strip() == "됨"
    assert _policy_files(kit_tmp) == []


def test_missing_cwd_returns_failure(kit_tmp, tmp_path):
    r = run_script(write_script(tmp_path, "print(1)"), cwd=tmp_path / "없는 곳")
    assert not r.ok and r.code is None and "실행하지 못했어요" in r.stderr
    assert _policy_files(kit_tmp) == []
    assert list((kit_tmp.runtime / "mcp" / "tmp").iterdir()) == []


def test_missing_script(tmp_path):
    r = run_script(tmp_path / "없는.py")
    assert not r.ok and "스크립트가 없어요" in r.stderr


def test_timeout_kills_whole_tree(kit_tmp, tmp_path):
    pidfile = tmp_path / "손자.pid"
    code = ("import subprocess, sys\n"
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            f"open(r'{pidfile}', 'w').write(str(p.pid))\n"
            "p.wait()\n")
    started = time.monotonic()
    r = run_script(write_script(tmp_path, code), timeout=5)
    assert r.timed_out and not r.ok and r.code is None
    assert time.monotonic() - started < 30
    pid = int(pidfile.read_text())
    try:
        assert not _alive(pid)
    finally:
        _kill(pid)


def test_returns_soon_when_grandchild_keeps_output_open(kit_tmp, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "_READ_GRACE", 1)
    pidfile = tmp_path / "손자.pid"
    code = ("import subprocess, sys\n"
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            f"open(r'{pidfile}', 'w').write(str(p.pid))\n"
            "print('끝')\n")
    started = time.monotonic()
    try:
        r = run_script(write_script(tmp_path, code), timeout=60)
        assert time.monotonic() - started < 20
        assert r.ok and r.stdout.strip() == "끝"
    finally:
        if pidfile.exists():
            _kill(int(pidfile.read_text()))
