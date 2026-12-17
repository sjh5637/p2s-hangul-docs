"""한글 COM 작업을 사용자 한글과 분리된 새 Hwp.exe 하나에서만 실행한다.

원본: p2s-masking 저장소 tools/hwp_com.py (2026-11-11). 이 저장소에서 쓰도록 경로만 바꿨다.
- 작업 전 보안 모듈이 이미 등록돼 있으면 중단한다. 작업 직전에만 등록하고 끝나면 반드시 해제한다.
- `DispatchEx` 로 새 Hwp.exe 를 띄우고, 사용자가 쓰던 Hwp.exe 는 건드리지 않는다(종료·연결 금지).
- 원본 경로는 열지 않는다. 작업 폴더(RUNTIME 안, 새 폴더)에 복사본을 만들어 연다.
- 시간 초과·무출력은 실패다. 반환값·쪽수·PDF·텍스트 출력으로 성공을 확인한다.

보통은 같은 폴더의 hwp.py 로 부른다. 직접 쓸 때(저장소 .venv 의 python):
    python -X utf8 hwp_com.py convert <원본.hwp> <작업폴더>   # HWP -> HWPX, 변환 전후 텍스트 동일 확인
    python -X utf8 hwp_com.py verify  <후보.hwpx> <작업폴더>  # 재열기·쪽수·PDF·텍스트 내보내기

작업폴더에는 source.*, converted.hwpx(convert), result.pdf, result.txt, result.json 이 생긴다.
결과 PDF 는 PNG 로 렌더링해 눈으로 확인한다(이 도구는 시각 검토를 대신하지 않는다).
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
REPO_ROOT = HERE.parents[4]
RUNTIME = Path(os.environ.get("P2S_HWP_RUNTIME", REPO_ROOT / ".runtime" / "hwp"))
KEY = r"Software\HNC\HwpAutomation\Modules"
VALUE = "FilePathCheckerModule"
CREATE_NO_WINDOW = 0x08000000


class HwpComError(Exception):
    pass


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def hwp_pids():
    cmd = "@(Get-Process Hwp -ErrorAction SilentlyContinue | ForEach-Object Id) -join ','"
    p = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True,
                       timeout=20, creationflags=CREATE_NO_WINDOW)
    if p.returncode:
        raise HwpComError("Hwp.exe 프로세스를 확인할 수 없음")
    return {int(x) for x in p.stdout.strip().split(",") if x.strip().isdigit()}


def registered_value():
    """등록된 보안 모듈 값(가리키는 DLL 경로). 등록돼 있지 않으면 None."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return str(winreg.QueryValueEx(key, VALUE)[0])
    except FileNotFoundError:
        return None


def module_registered():
    return registered_value() is not None


def already_registered_message():
    """이미 등록돼 있을 때 알릴 문장. 값이 가리키는 DLL이 어디 것인지 보여 준다."""
    path = registered_value() or "(값을 읽지 못함)"
    exists = "있음" if Path(path).is_file() else "없음"
    return (f"보안 모듈이 이미 등록돼 있음: 값이 가리키는 DLL = {path} (파일 {exists}). "
            "한글 작업이 진행 중이 아니고 이 키트의 DLL도 아니면, 다른 한글 자동화가 해제하지 않고 남긴 값이다. "
            "지우기 전에 사용자에게 알리고 백업(reg export)한다")


def unregister_module():
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        try:
            winreg.DeleteValue(key, VALUE)
        except FileNotFoundError:
            pass


def find_dll():
    """보안 승인 모듈 DLL: 환경변수 P2S_HWP_DLL, 없으면 설치된 pyhwpx 패키지 안의 것."""
    env = os.environ.get("P2S_HWP_DLL")
    if env:
        return Path(env)
    spec = importlib.util.find_spec("pyhwpx")
    if spec is None or not spec.origin:
        raise HwpComError("pyhwpx 미설치: 저장소 루트에서 setup.ps1 실행 또는 P2S_HWP_DLL 지정 필요")
    return Path(spec.origin).parent / "FilePathCheckerModule.dll"


def prepare_workdir(source, workdir):
    """작업폴더를 RUNTIME 안에 새로 만들고 원본 복사본을 둔다. 원본 해시를 돌려준다."""
    source, workdir = Path(source).resolve(), Path(workdir).resolve()
    if not source.is_file() or source.stat().st_size == 0:
        raise HwpComError(f"원본 없음 또는 빈 파일: {source}")
    if RUNTIME.resolve() not in workdir.parents:
        raise HwpComError(f"작업폴더는 {RUNTIME} 안이어야 함")
    if workdir.exists():
        raise HwpComError(f"이미 있는 작업폴더는 쓰지 않음: {workdir}")
    workdir.mkdir(parents=True)
    copy = workdir / f"source{source.suffix.lower()}"
    shutil.copy2(source, copy)
    digest = sha256(source)
    if sha256(copy) != digest:
        raise HwpComError("원본 복사본 해시 불일치")
    return copy, digest


# ---- worker: 새 Hwp.exe 안에서 한 작업 ------------------------------------------------

def _mark(workdir, phase):
    (workdir / "phase.json").write_text(json.dumps({"phase": phase, "time": time.time()}), encoding="utf-8")


def worker(mode, workdir):
    import winreg
    workdir = Path(workdir)
    source = next(workdir.glob("source.*"))
    pdf, text = workdir / "result.pdf", workdir / "result.txt"
    target = workdir / "converted.hwpx" if mode == "convert" else None
    if mode == "convert" and source.suffix != ".hwp":
        raise HwpComError("convert 는 .hwp 원본만")
    if mode == "verify" and source.suffix != ".hwpx":
        raise HwpComError("verify 는 .hwpx 만")
    dll = find_dll()
    if not dll.is_file():
        raise HwpComError(f"보안 승인 모듈 DLL 없음: {dll}")

    before_pids = hwp_pids()
    result = {"ok": False, "mode": mode, "source_sha256": sha256(source)}
    h, isolated_pid, registered = None, None, False
    try:
        if module_registered():
            raise HwpComError(already_registered_message())
        _mark(workdir, "register")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            winreg.SetValueEx(key, VALUE, 0, winreg.REG_SZ, str(dll))
        registered = True
        _mark(workdir, "dispatch")
        import win32com.client
        h = win32com.client.DispatchEx("HWPFrame.HwpObject.1")
        new_pids = set()
        for _ in range(100):
            new_pids = hwp_pids() - before_pids
            if new_pids:
                break
            time.sleep(0.1)
        if len(new_pids) != 1:
            raise HwpComError("새 Hwp.exe 를 하나로 특정하지 못함(분리 미확인)")
        isolated_pid = next(iter(new_pids))
        result["isolation"] = "PASS"
        h.XHwpWindows.Item(0).Visible = False
        if not h.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule"):
            raise HwpComError("RegisterModule 이 False")
        _mark(workdir, "open")
        if not h.Open(str(source), "HWP" if mode == "convert" else "HWPX", "forceopen:true"):
            raise HwpComError("Open 이 False")
        pages_before = int(h.PageCount)
        if pages_before < 1:
            raise HwpComError("쪽수 0")
        before_text = None
        if mode == "convert":
            before_text = workdir / "source.txt"
            _mark(workdir, "source_text")
            if not h.SaveAs(str(before_text), "UNICODE", ""):
                raise HwpComError("원본 텍스트 내보내기 실패")
            _mark(workdir, "save_hwpx")
            if not h.SaveAs(str(target), "HWPX", "") or not target.is_file() or not target.stat().st_size:
                raise HwpComError("HWPX 저장 실패")
            h.Clear(1)
            _mark(workdir, "reopen_hwpx")
            if not h.Open(str(target), "HWPX", "forceopen:true"):
                raise HwpComError("변환된 HWPX 재열기 실패")
        pages_after = int(h.PageCount)
        if pages_after != pages_before:
            raise HwpComError(f"쪽수 변경 {pages_before}->{pages_after}")
        _mark(workdir, "pdf")
        if not h.SaveAs(str(pdf), "PDF", "") or not pdf.is_file() or not pdf.stat().st_size:
            raise HwpComError("PDF 내보내기 실패")
        _mark(workdir, "text")
        if not h.SaveAs(str(text), "UNICODE", "") or not text.is_file() or not text.stat().st_size:
            raise HwpComError("텍스트 내보내기 실패")
        result.update(ok=True, pages_before=pages_before, pages_after=pages_after,
                      pdf_sha256=sha256(pdf), text_sha256=sha256(text),
                      target_sha256=sha256(target) if target else None)
        if before_text is not None:
            result["text_exact"] = sha256(before_text) == result["text_sha256"]
            if not result["text_exact"]:
                raise HwpComError("HWP 와 변환된 HWPX 의 텍스트가 다름")
        _mark(workdir, "complete")
    except Exception as exc:
        result.update(ok=False, error=f"{type(exc).__name__}: {exc}")
    finally:
        if h is not None and isolated_pid is not None:
            try:
                h.Quit()
            except Exception:
                result["quit_error"] = True
        if registered:
            unregister_module()
        h = None
        deadline = time.monotonic() + 8
        after = hwp_pids()
        while isolated_pid in after and time.monotonic() < deadline:
            time.sleep(0.25)
            after = hwp_pids()
        result["existing_hwp_preserved"] = before_pids.issubset(after)
        result["new_hwp_remaining"] = sorted(after - before_pids)
        result["module_registered_after"] = module_registered()
        (workdir / "worker_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = (result["ok"] and not result.get("quit_error") and result["existing_hwp_preserved"]
          and not result["new_hwp_remaining"] and not result["module_registered_after"])
    return 0 if ok else 1


# ---- runner: 제한 시간·정리·결과 기록 ----------------------------------------------------

def run(mode, source, workdir, timeout=600):
    if module_registered():
        raise HwpComError(already_registered_message())
    copy, source_digest = prepare_workdir(source, workdir)
    workdir = copy.parent
    before = hwp_pids()
    status, rc, started = "RUNNER_ERROR", None, time.time()
    try:
        with open(workdir / "worker.log", "w", encoding="utf-8") as log:
            try:
                p = subprocess.run([sys.executable, "-X", "utf8", str(HERE), "_worker", mode, str(workdir)],
                                   cwd=HERE.parent, stdout=log, stderr=subprocess.STDOUT, timeout=timeout,
                                   creationflags=CREATE_NO_WINDOW)
                rc = p.returncode
                status = "COM_OK" if rc == 0 else "COM_FAILED"
            except subprocess.TimeoutExpired:
                status = "TIMEOUT"
    finally:
        unregister_module()
    after = hwp_pids()
    worker_result = workdir / "worker_result.json"
    w = json.loads(worker_result.read_text(encoding="utf-8")) if worker_result.is_file() else {}
    if status == "COM_OK" and (not before.issubset(after) or after - before):
        status = "PROCESS_CLEANUP_UNVERIFIED"
    result = {
        "status": status, "mode": mode, "return_code": rc, "elapsed_seconds": round(time.time() - started, 1),
        "source_unchanged": sha256(source) == source_digest,
        "pages": w.get("pages_after"), "text_exact": w.get("text_exact"), "error": w.get("error"),
        "existing_hwp_preserved": before.issubset(after), "new_hwp_remaining": sorted(after - before),
        "module_registered_after": module_registered(),
        "outputs": {k: str(workdir / n) for k, n in (("pdf", "result.pdf"), ("text", "result.txt"),
                                                     ("hwpx", "converted.hwpx")) if (workdir / n).is_file()},
    }
    (workdir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["_worker"]:
        return worker(argv[1], argv[2])
    ap = argparse.ArgumentParser(prog="python hwp_com.py")
    ap.add_argument("mode", choices=["convert", "verify"])
    ap.add_argument("source")
    ap.add_argument("workdir", help=f"{RUNTIME} 안의 새 폴더")
    ap.add_argument("--timeout", type=int, default=600)
    a = ap.parse_args(argv)
    try:
        result = run(a.mode, a.source, a.workdir, a.timeout)
    except HwpComError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "COM_OK" and result["source_unchanged"] else 1


if __name__ == "__main__":
    sys.exit(main())
