"""키트 경로 도우미. 환경 변수는 부를 때마다 읽는다(캐시하지 않는다)."""

import os
from pathlib import Path


def kit_root() -> Path:
    env = os.environ.get("P2S_KIT_ROOT")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2]


def skills_dir() -> Path:
    return kit_root() / ".claude" / "skills"


def jobs_dir() -> Path:
    env = os.environ.get("P2S_JOBS_DIR")
    return Path(env) if env else kit_root() / "작업"


def runtime_dir() -> Path:
    env = os.environ.get("P2S_RUNTIME_DIR")
    return Path(env) if env else kit_root() / ".runtime"


def mcp_dir() -> Path:
    d = runtime_dir() / "mcp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def docs_dir() -> Path:
    env = os.environ.get("P2S_DOCS_DIR")
    return Path(env) if env else kit_root() / "docs"


def script(rel: str) -> Path:
    p = skills_dir() / rel
    if not p.is_file():
        raise FileNotFoundError(f"{rel} 스크립트가 없어요. setup.ps1을 실행했는지 확인해 주세요")
    return p


def job_of(path: Path) -> str | None:
    """경로가 jobs_dir()/<작업>/… 안이면 <작업> 폴더 이름, 아니면 None."""
    try:
        rel = Path(os.path.abspath(path)).relative_to(os.path.abspath(jobs_dir()))
    except ValueError:
        return None
    return rel.parts[0] if len(rel.parts) >= 2 else None
