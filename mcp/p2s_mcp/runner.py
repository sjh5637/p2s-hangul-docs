"""모든 키트 스크립트를 돌리는 공통 통로.

스크립트는 .venv 파이썬 하위 프로세스에서 `_guarded_run.py`를 거쳐 돈다. 첫째 겹은 그 안의 쓰기 감시
(원본/ 쓰기와 있던 파일 덮어쓰기를 막는다), 둘째 겹은 실행 전후 대조(감시가 못 보는 손자 프로세스·
C 수준 쓰기를 잡는다)다. 대조에서 이번 실행에 넘긴 파일이나 원본 폴더에 있던 파일이 바뀌었으면
실패(violations)로, 그 밖의 파일이 바뀌었거나 원본 폴더에 새 파일이 생겼으면 알림(notices)으로 돌려준다.
사용자가 그동안 한글로 저장하거나 원본을 넣었을 수 있기 때문이다.
창을 띄우지 않고, 서버의 stdin을 물려주지 않으며, 서버 stdout에는 아무것도 쓰지 않는다.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from . import guards, paths

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows 밖에서는 0이어야 Popen이 받는다
GUARD_TAG = "P2S-GUARD"
_GUARDED_RUN = Path(__file__).with_name("_guarded_run.py")
_TRIM_OVER = 20_000  # 이보다 길면
_TRIM_KEEP = 10_000  # 앞뒤로 이만큼만 남긴다
_KILL_WAIT = 10  # 프로세스 트리를 끊은 뒤 끝나기를 기다리는 시간(초)
_READ_GRACE = 5  # 스크립트가 끝난 뒤 출력 통로가 닫히기를 기다리는 시간(초). 손자 프로세스가 쥐고 있을 수 있다
NOTICE = "실행하는 동안 바뀐 파일이 있어요. 직접 저장했을 수 있어요"


@dataclass
class RunResult:
    ok: bool
    code: int | None
    stdout: str
    stderr: str
    seconds: float
    timed_out: bool
    violations: list[str]  # 감시가 막은 일과 이번 실행에 넘긴 파일의 변화. 있으면 ok는 False
    stdout_file: str | None = None  # stdout이 길어 잘렸으면 잘리기 전 전체를 담은 파일
    # 실행하는 동안 바뀐 그 밖의 파일(사용자가 직접 저장했을 수 있다). 알리기만 하고 ok는 바꾸지 않는다
    notices: list[str] = field(default_factory=list)


def full_stdout(run: RunResult) -> str:
    """잘리기 전 stdout 전체. 길어서 파일에 남겼으면 그 파일을 읽는다(못 읽으면 잘린 것을 준다).
    도구가 출력을 읽어 셈하거나 목록을 만들 때는 run.stdout 대신 이것을 쓴다."""
    if run.stdout_file:
        try:
            return Path(run.stdout_file).read_text(encoding="utf-8")
        except OSError:
            pass
    return run.stdout


# ---- 환경 ----

def system_windows_dir() -> str:
    import ctypes

    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetSystemWindowsDirectoryW(buf, len(buf))
    return buf.value


def _windows_dir() -> str:
    return os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or system_windows_dir()


def child_env() -> dict[str, str]:
    """하위 프로세스 환경. MCP 클라이언트가 환경 변수를 줄여 넘기면(파이썬 MCP 클라이언트는 WINDIR을 뺀다)
    한글 COM이 "서버 실행이 실패했습니다"로 실패하므로(2026-11-28 확인) 빠진 WINDIR·SYSTEMROOT를 채운다."""
    env = dict(os.environ)  # 윈도우에서 os.environ의 이름은 대문자다
    if not IS_WINDOWS:
        return env  # WINDIR·SYSTEMROOT는 Windows에만 있다
    windows = _windows_dir()
    for name in ("SYSTEMROOT", "WINDIR"):
        if not env.get(name):
            env[name] = windows
    return env


# ---- 경로 ----

def _absolute(item, base: Path) -> Path | None:
    """상대 경로는 base(하위 프로세스의 작업 폴더) 기준으로 붙인다. 쓸 수 없는 값은 None."""
    try:
        text = os.fsdecode(item)
    except TypeError:
        return None
    if not text:
        return None
    p = paths.strip_extended(text)
    return p if p.is_absolute() else base / p


def _key(path) -> tuple[str, ...] | None:
    try:
        return paths.norm_parts(path)
    except (OSError, ValueError):
        return None


def _normalized(items, base: Path) -> list[tuple[Path, tuple[str, ...]]]:
    found = []
    for item in items:
        p = _absolute(item, base)
        key = _key(p) if p is not None else None
        if key is not None:
            found.append((p, key))
    return found


def _existing_files(args: Sequence[str], base: Path) -> list[Path]:
    found = []
    for a in args:
        p = _absolute(a, base)
        try:
            if p is not None and p.is_file():
                found.append(p)
        except (OSError, ValueError):
            continue
    return found


# ---- 출력 ----

def _trim(text: str) -> str:
    if len(text) <= _TRIM_OVER:
        return text
    return f"{text[:_TRIM_KEEP]}…({len(text) - 2 * _TRIM_KEEP}자 줄임)…{text[-_TRIM_KEEP:]}"


def _save_full(text: str) -> str | None:
    """잘리기 전 출력 전체를 mcp_dir()/out/<uuid>.txt(새 파일)에 남긴다. 남기지 못하면 None."""
    try:
        directory = paths.mcp_dir() / "out"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{uuid.uuid4().hex}.txt"
        with open(path, "x", encoding="utf-8") as f:
            f.write(text)
        return str(path)
    except OSError:
        return None


def _decode(chunks: list[bytes]) -> str:
    return b"".join(list(chunks)).decode("utf-8", errors="replace").replace("\r\n", "\n")


def _guard_lines(text: str) -> list[str]:
    """감시가 막은 일. 감시가 남긴 줄과 오류 추적의 마지막 줄이 같은 말이라 한 번만 센다."""
    found: list[str] = []
    for line in text.splitlines():
        i = line.find(GUARD_TAG)
        if i >= 0:
            message = line[i:].strip()
            if message not in found:
                found.append(message)
    return found


def _change_message(change: guards.Change) -> str:
    what = "원본 파일" if change.in_original else "기존 파일"
    tail = " (지워졌어요)" if change.kind == "removed" else ""
    return f"{what}이 바뀌었어요: {change.path}{tail}"


def _notice_message(change: guards.Change) -> str:
    tail = {"removed": " (지워졌어요)", "added": " (원본 폴더에 새로 생겼어요)"}.get(change.kind, "")
    return f"{NOTICE}: {change.path}{tail}"


def _sort_changes(changes: list[guards.Change], owned_keys: list, own_keys: set) -> tuple[list[str], list[str]]:
    """실행 전후 대조에서 나온 변화를 (위반, 알림)으로 나눈다.
    - 원본 밖이고 맡긴 폴더 안: 감시처럼 문제 삼지 않는다.
    - 이번 실행에 넘긴 파일(인자로 준 파일, 출력으로 정한 파일): 위반. 실행이 그 파일을 바꾼 것으로 본다.
    - 원본 폴더에 있던 파일이 바뀌거나 지워짐: 위반. 원본은 아무도 고치지 않으므로 사용자 저장으로 보지 않는다.
    - 그 밖(다른 작업 파일, 원본 폴더에 새로 넣은 파일 등): 알림. 실행하는 동안 사용자가 한글로 저장하거나
      원본을 넣었을 수 있어 실패로 보지 않는다.
    (새 출력은 실행 전 기록에 없으니 대조에 나오지 않는다. 나오는 것은 이미 있던 파일의 변화와 원본 폴더의 새 파일이다.)"""
    violations, notices = [], []
    for change in changes:
        key = _key(change.path)
        if not change.in_original and key is not None and any(key[: len(o)] == o for o in owned_keys):
            continue
        if (key is not None and key in own_keys) or (change.in_original and change.kind != "added"):
            violations.append(_change_message(change))
        else:
            notices.append(_notice_message(change))
    return violations, notices


def _missing(p: Path) -> bool:
    try:
        return not os.path.lexists(p)
    except (OSError, ValueError):
        return False


# ---- 실행 ----

def _pump(stream, chunks: list[bytes]) -> None:
    """읽는 대로 모은다(끝까지 못 읽어도 그때까지 모은 것은 남는다). 통로는 다 읽은 뒤 이 스레드가 닫는다
    (읽는 중에 다른 스레드가 닫으면 멈출 수 있다)."""
    try:
        while True:
            data = stream.read1(65536)
            if not data:
                break
            chunks.append(data)
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _feed(stream, data: bytes) -> None:
    try:
        stream.write(data)
    except (OSError, ValueError):
        pass  # 스크립트가 입력을 읽지 않고 끝났다
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _kill_tree(proc: subprocess.Popen) -> None:
    if not IS_WINDOWS:
        try:  # _execute가 새 세션으로 띄웠으므로 그 프로세스 그룹이 곧 트리다
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
    else:
        taskkill = Path(_windows_dir()) / "System32" / "taskkill.exe"
        try:
            subprocess.run(
                [str(taskkill) if taskkill.is_file() else "taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW, timeout=_KILL_WAIT)
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        proc.kill()  # taskkill이 못 끊었어도 바로 아래 프로세스는 끊는다
    except OSError:
        pass


def _execute(cmd: list[str], env: dict, cwd: Path | None, stdin: str | None, timeout: int):
    started = time.monotonic()
    proc = subprocess.Popen(
        cmd, cwd=cwd, env=env,
        stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=CREATE_NO_WINDOW,
        start_new_session=not IS_WINDOWS)  # Windows 밖에서는 트리째 끊을 수 있게 새 프로세스 그룹으로
    out_chunks: list[bytes] = []
    err_chunks: list[bytes] = []
    readers = [threading.Thread(target=_pump, args=(proc.stdout, out_chunks), daemon=True),
               threading.Thread(target=_pump, args=(proc.stderr, err_chunks), daemon=True)]
    for t in readers:
        t.start()
    if stdin is not None:
        threading.Thread(target=_feed, args=(proc.stdin, stdin.encode("utf-8")), daemon=True).start()
    timed_out = False
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out, code = True, None
        _kill_tree(proc)
        try:
            proc.wait(timeout=_KILL_WAIT)
        except subprocess.TimeoutExpired:
            pass
    seconds = round(time.monotonic() - started, 2)
    deadline = time.monotonic() + _READ_GRACE
    for t in readers:
        t.join(max(0.0, deadline - time.monotonic()))
    return code, _decode(out_chunks), _decode(err_chunks), seconds, timed_out


def run_script(script: Path, args: Sequence[str] = (), *, outputs: Sequence[Path] = (),
               owned_dirs: Sequence[Path] = (), timeout: int = 300, extra_paths: Sequence[Path] = (),
               cwd: Path | None = None, stdin: str | None = None) -> RunResult:
    """스크립트를 쓰기 감시를 건 하위 파이썬에서 돌린다.

    outputs: 새로 만들 출력 파일. 실행 전에 이미 있던 것은 허용 출력으로 치지 않는다(덮어쓰기를 막는다).
    owned_dirs: 안에서 마음대로 써도 되는 폴더(mcp_dir()는 늘 포함). 하위 프로세스의 TEMP·TMP는
    mcp_dir()/tmp/<uuid>/(이번 실행 전용, 끝나면 지운다)다. 시스템 임시 폴더에 원래 있던 파일은 덮어쓸 수 없다.
    원본 폴더는 어느 경우에도 쓸 수 없다."""
    script = Path(os.path.abspath(script))
    args = [os.fsdecode(a) for a in args]
    base = Path(os.path.abspath(cwd)) if cwd is not None else Path.cwd()
    run_id = uuid.uuid4().hex
    run_tmp = paths.mcp_dir() / "tmp" / run_id
    all_outputs = _normalized(outputs, base)
    output_list = [(p, k) for p, k in all_outputs if _missing(p)]
    owned_list = _normalized([*owned_dirs, paths.mcp_dir(), run_tmp], base)
    policy = {
        "forbidden_dirs": [str(d) for d in guards.original_dirs()],
        "outputs": [str(p) for p, _ in output_list],
        "owned_dirs": [str(p) for p, _ in owned_list],
    }
    env = child_env()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    for name in ("TEMP", "TMP"):
        env[name] = str(run_tmp)
    if "TMPDIR" in env:  # 파이썬 tempfile은 TMPDIR을 먼저 본다
        env["TMPDIR"] = str(run_tmp)
    python_path = [str(p) for p, _ in _normalized(extra_paths, base)] + [str(script.parent)]
    if env.get("PYTHONPATH"):
        python_path.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(python_path)

    # 이번 실행에 넘긴 파일: 인자로 준 있는 파일과 출력으로 정했는데 이미 있던 파일. 작업 폴더 밖이어도 대조한다
    own_files = _existing_files(args, base) + [p for p, k in all_outputs if (p, k) not in output_list]
    own_keys = {k for k in (_key(p) for p in own_files) if k is not None}
    before = guards.Snapshot.take(own_files)
    policy_dir = paths.mcp_dir() / "policy"
    policy_dir.mkdir(parents=True, exist_ok=True)
    policy_path = policy_dir / f"{run_id}.json"
    policy_written = False
    run_tmp.mkdir(parents=True)
    try:
        with open(policy_path, "x", encoding="utf-8") as f:  # 남의 정책 파일을 덮어쓰지 않는다
            policy_written = True
            json.dump(policy, f, ensure_ascii=False)
        cmd = [sys.executable, "-X", "utf8", str(_GUARDED_RUN), str(policy_path), str(script), *args]
        try:
            code, out, err, seconds, timed_out = _execute(
                cmd, env, base if cwd is not None else None, stdin, timeout)
        except OSError as e:
            return RunResult(False, None, "", f"스크립트를 실행하지 못했어요: {e}", 0.0, False, [])
    finally:
        if policy_written:
            try:
                policy_path.unlink(missing_ok=True)
            except OSError:
                pass
        shutil.rmtree(run_tmp, ignore_errors=True)  # 손자 프로세스가 쥐고 있으면 남을 수 있다(최선만 다한다)

    after = guards.Snapshot.take(own_files)
    violations, notices = _sort_changes(before.diff(after), [k for _, k in owned_list], own_keys)
    violations += [line for line in _guard_lines(err) if line not in violations]
    ok = code == 0 and not timed_out and not violations
    stdout_file = _save_full(out) if len(out) > _TRIM_OVER else None
    return RunResult(ok, code, _trim(out), _trim(err), seconds, timed_out, violations, stdout_file, notices)
