"""키트 경로 도우미. 환경 변수는 부를 때마다 읽는다(캐시하지 않는다)."""

import os
import unicodedata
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


def norm_parts(path) -> tuple[str, ...]:
    """비교용 경로 조각. resolve(없는 폴더도 됨) + 대소문자·유니코드 정규화 + 끝의 점·공백 제거.
    `..`, 슬래시 방향, 대소문자가 달라도 같은 곳이면 같은 값이 나온다."""
    resolved = Path(path).resolve(strict=False)
    parts = []
    for part in resolved.parts:
        part = unicodedata.normalize("NFC", os.path.normcase(part))
        stripped = part.rstrip(". ")  # 윈도우는 "원본."·"원본 "을 "원본"으로 본다
        parts.append(stripped or part)
    return tuple(parts)


def relative_parts(path, base) -> tuple[str, ...] | None:
    """path가 base 안(또는 base 자신)이면 base 이후 조각(비교용 정규화본), 아니면 None."""
    p, b = norm_parts(path), norm_parts(base)
    if p[: len(b)] != b:
        return None
    return p[len(b):]


def job_of(path: Path) -> str | None:
    """경로가 jobs_dir()/<작업>/… 안이면 <작업> 폴더 이름, 아니면 None."""
    rel = relative_parts(path, jobs_dir())
    if rel is None or len(rel) < 2:
        return None
    resolved = Path(path).resolve(strict=False)
    return resolved.parts[len(Path(jobs_dir()).resolve(strict=False).parts)]
