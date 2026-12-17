"""MCP 서버. 도구 모듈마다 register(server)로 도구·자료·프롬프트를 단다.

키트 스크립트는 import하지 않고 공통 실행 통로(runner)가 .venv 파이썬 하위 프로세스로 돌린다
(원본 보호, 덮어쓰기 금지, 하위 프로세스 입력 비우기). 키트 위치는 paths.kit_root()가 정한다.
서버는 stdout에 MCP 통신 말고는 아무것도 쓰지 않는다(PyMuPDF 메시지도 stderr로 돌린다, quiet_pymupdf).

환경 변수:
- P2S_MCP_TOOLS: all(기본) | core. core면 묶음이 extra인 모듈(tools_docs, tools_hwpx)을 달지 않는다.
  모르는 값은 all로 본다.
- P2S_MCP_REQUIRE_KIT_CWD=1: 서버를 켠 위치가 키트 밖이면 안내문·도구·자료·프롬프트를 하나도 내지 않는다
  (다른 폴더의 세션에 끼어들지 않게. 전역 등록했을 때를 막는 안전망).
"""

import os
import shutil
import stat
import threading
import time
from collections.abc import Mapping
from pathlib import Path

import pymupdf
from mcp.server.fastmcp import FastMCP

from . import guards, improve, jobs, knowledge, paths, tools_docs, tools_hwpx, tools_preview, tools_verify

NAME = "p2s-hangul"
MODULES = (jobs, tools_verify, tools_preview, knowledge, improve, tools_docs, tools_hwpx)  # 모듈마다 GROUP이 있다
TOOLS_ENV = "P2S_MCP_TOOLS"
REQUIRE_KIT_ENV = "P2S_MCP_REQUIRE_KIT_CWD"
CORE = "core"

# 켤 때 지우는 MCP 자기 파일(mcp_dir() 기준)
SHORT_LIVED = ("tmp", "policy")  # 실행마다 쓰고 지우는 임시 입력·감시 규칙. 남았으면 실행이 끊긴 것
SHORT_LIVED_AGE = 24 * 3600
OUT_DIR = "out"  # 잘린 출력 전체(full_output). 결과에서 경로를 알려 주므로 조금 더 둔다
OUT_AGE = 7 * 24 * 3600


def _inside_kit(cwd: Path | None) -> bool:
    try:
        where = Path.cwd() if cwd is None else Path(cwd)
        return paths.relative_parts(where, paths.kit_root()) is not None
    except (OSError, ValueError):
        return False


def quiet_pymupdf() -> None:
    """PyMuPDF는 고장 난 PDF를 읽을 때 "MuPDF error: …"를 기본으로 sys.stdout에 찍는다. 서버는 프로세스 안에서
    PDF를 읽으므로(쪽수, 남은 공간, 미리보기) 그 말을 stderr(fd 2)로 돌린다. 서버 stdout은 MCP 통로다.
    환경 변수(PYMUPDF_MESSAGE)로 하지 않는다: 하위 프로세스로 도는 키트 스크립트는 명령줄 때와 같게 둔다.
    stderr가 없는 프로세스면 버린다(stdout으로 두지는 않는다).
    PyMuPDF 2.x는 레이아웃 분석기가 없으면 find_tables 첫 호출 때 설치 권유를 print(= stdout)로 찍는다. 그것도 끈다."""
    try:
        pymupdf.set_messages(fd=2)
    except OSError:
        pymupdf.set_messages(path=os.devnull)
    if hasattr(pymupdf, "no_recommend_layout"):
        pymupdf.no_recommend_layout()


def build_server(cwd: Path | None = None, env: Mapping[str, str] | None = None) -> FastMCP:
    """서버를 만든다. cwd는 서버를 켠 위치(기본: 지금 위치), env는 환경 변수(기본: os.environ)."""
    quiet_pymupdf()
    env = os.environ if env is None else env
    inside = _inside_kit(cwd)
    if env.get(REQUIRE_KIT_ENV) == "1" and not inside:
        return FastMCP(NAME)  # 키트 밖: 안내문도 도구도 없다
    core_only = str(env.get(TOOLS_ENV, "")).strip().lower() == CORE
    server = FastMCP(NAME, instructions=knowledge.instructions())
    for module in MODULES:
        if not core_only or module.GROUP == CORE:
            module.register(server)
    if inside:
        start_housekeeping()
    return server


# ---- 켤 때 정리 ----

def _is_link(path) -> bool:
    """심볼릭 링크나 정션(재분석 지점). 상태를 못 읽어도 링크로 보고 건드리지 않는다."""
    try:
        st = os.lstat(path)
    except OSError:
        return True
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _newest_mtime(folder: Path) -> float:
    """폴더와 그 안(링크는 따라가지 않음)에서 가장 늦은 수정시각."""
    newest = os.lstat(folder).st_mtime
    for root, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if not _is_link(os.path.join(root, d))]
        for n in (*dirs, *names):
            try:
                newest = max(newest, os.lstat(os.path.join(root, n)).st_mtime)
            except OSError:
                continue
    return newest


def _remove_older(folder: Path, cutoff: float, files_only: bool = False, suffix: str | None = None) -> None:
    """folder 바로 아래 항목 중 cutoff보다 오래된 것만 지운다. 링크는 건드리지 않는다."""
    try:
        entries = list(folder.iterdir())
    except OSError:
        return
    for entry in entries:
        try:
            if _is_link(entry) or (suffix and entry.suffix.lower() != suffix):
                continue
            if entry.is_dir():
                if not files_only and _newest_mtime(entry) < cutoff:
                    shutil.rmtree(entry, ignore_errors=True)
            elif entry.is_file() and entry.stat().st_mtime < cutoff:
                entry.unlink()
        except Exception:
            continue


def housekeeping() -> None:
    """서버를 켤 때 한 번 돈다. 작업 폴더의 해시 캐시를 데우고, MCP가 남긴 오래된 임시 파일만 지운다.
    지우는 것: mcp_dir()의 tmp/·policy/ 안 24시간 지난 항목, out/*.txt 중 7일 지난 파일. 그 밖은 건드리지 않는다.
    오류는 모두 삼키고, 화면(stdout)에 아무것도 쓰지 않는다."""
    try:
        guards.Snapshot.take()
    except Exception:
        pass
    try:
        base = paths.mcp_dir()
        now = time.time()
        for sub in SHORT_LIVED:
            _remove_older(base / sub, now - SHORT_LIVED_AGE)
        _remove_older(base / OUT_DIR, now - OUT_AGE, files_only=True, suffix=".txt")
    except Exception:
        pass


def start_housekeeping() -> threading.Thread:
    """정리를 바탕 스레드로 띄우고 바로 돌아온다(서버가 켜지는 것을 늦추지 않는다)."""
    thread = threading.Thread(target=housekeeping, name="p2s-housekeeping", daemon=True)
    thread.start()
    return thread
