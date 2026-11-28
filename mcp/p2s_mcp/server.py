"""MCP 서버 뼈대(0단계 시험판).

시험 도구 둘만 단다. 키트 스크립트는 import하지 않고 .venv 파이썬 하위 프로세스로 돌린다.
서버는 stdout에 MCP 통신 말고는 아무것도 쓰지 않는다. 하위 프로세스의 입출력은 모두 받아 오고,
입력은 비워 둔다(서버의 stdin을 물려받으면 MCP 통신을 읽어 갈 수 있다).
보호 장치(원본 보호, 덮어쓰기 금지, COM 잠금)는 아직 없다. Task 1~5에서 더한다.
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from .runner import CREATE_NO_WINDOW, child_env

KIT_ROOT = Path(__file__).resolve().parents[2]
VERIFY_SCRIPTS = KIT_ROOT / ".claude" / "skills" / "p2s-hwpx-verify" / "scripts"
SPIKE_DIR = KIT_ROOT / ".runtime" / "hwp" / "mcp_spike"
# 0단계 기록용: MCP 클라이언트가 서버에 넘긴 환경 변수(고치기 전)
CLIENT_ENV = {"count": len(os.environ), "had_WINDIR": "WINDIR" in os.environ,
              "had_SYSTEMROOT": "SYSTEMROOT" in os.environ}


def _resolve(file: str) -> Path:
    """상대 경로는 키트 맨 위 기준으로 푼다(서버를 띄운 위치와 상관없게)."""
    p = Path(file)
    return (p if p.is_absolute() else KIT_ROOT / p).resolve()


def _run(args: list[str], timeout: int) -> dict:
    started = time.monotonic()
    try:
        p = subprocess.run(
            [sys.executable, "-X", "utf8", *args],
            cwd=KIT_ROOT, env=child_env(), stdin=subprocess.DEVNULL, capture_output=True,
            encoding="utf-8", errors="replace", timeout=timeout, creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return {"exit_code": None, "output": None, "error": f"시간 초과({timeout}초)",
                "elapsed_seconds": round(time.monotonic() - started, 1)}
    out = p.stdout.strip()
    try:
        output = json.loads(out)
    except json.JSONDecodeError:
        output = out
    return {
        "exit_code": p.returncode,
        "output": output,
        "stderr": p.stderr.strip()[-2000:],
        "elapsed_seconds": round(time.monotonic() - started, 1),
    }


def _spike_info() -> dict:
    """0단계 기록용: 이 서버를 누가 어디서 띄웠는지."""
    return {"server_cwd": os.getcwd(), "server_python": sys.executable, "kit_root": str(KIT_ROOT),
            "client_env": CLIENT_ENV}


def _new_workdir(stem: str) -> Path:
    base = SPIKE_DIR / f"{stem}_{datetime.now():%Y%m%d_%H%M%S}"
    workdir, n = base, 1
    while workdir.exists():
        n += 1
        workdir = base.with_name(f"{base.name}_{n}")
    return workdir


def build_server() -> FastMCP:
    server = FastMCP("p2s-hangul")

    @server.tool()
    def hwpx_doctor(file: str) -> dict:
        """HWPX 파일을 한글로 열기 전에 정적으로 검사한다(hwpx_doctor.py --json 결과 그대로).
        file: .hwpx 경로(상대 경로는 키트 맨 위 기준)."""
        src = _resolve(file)
        result = _run([str(VERIFY_SCRIPTS / "hwpx_doctor.py"), str(src), "--json"], timeout=120)
        return {"file": str(src), **result, "spike": _spike_info()}

    @server.tool()
    def hangul_verify(file: str) -> dict:
        """사용자 한글과 분리된 숨은 새 한글로 HWPX 복사본을 열어 쪽수·PDF·글을 뽑는다(hwp.py verify).
        1~5분 걸린다. 성공은 output.status가 COM_OK이고 output.module_registered_after가 false일 때.
        file: .hwpx 경로(상대 경로는 키트 맨 위 기준)."""
        src = _resolve(file)
        workdir = _new_workdir(src.stem)
        # hwp.py 는 스스로 300초에서 끊고 숨은 한글·모듈을 정리한다. 여기서 먼저 죽이면 그 정리를 건너뛰므로
        # 바깥 제한(420초)은 그보다 길게, 클라이언트 제한(600초)보다 짧게 둔다.
        result = _run([str(VERIFY_SCRIPTS / "hwp.py"), "verify", str(src), str(workdir)], timeout=420)
        return {"file": str(src), "workdir": str(workdir), **result, "spike": _spike_info()}

    return server
