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


_EXT_PREFIXES = ("\\\\?\\", "\\\\.\\", "//?/", "//./")


def strip_extended(path) -> Path:
    """윈도우 확장 접두사(역슬래시 둘, 물음표, 역슬래시)를 걷어 내고 드라이브 문자 경로나 UNC 경로로 바꾼다.
    드라이브 문자나 UNC가 아닌 형식(볼륨 GUID, 장치 이름 등)은 그대로 둔다."""
    s = os.fspath(path)
    if s[:4] in _EXT_PREFIXES:
        rest = s[4:]
        if rest[:4].upper() in ("UNC\\", "UNC/"):
            return Path("\\\\" + rest[4:])
        if rest[1:2] == ":":
            return Path(rest)
    return Path(s)


def is_unsupported_extended(path) -> bool:
    """확장 접두사가 붙었는데 드라이브 문자나 UNC로 풀 수 없는 경로(볼륨 GUID, 장치 이름 등)."""
    s = os.fspath(path)
    return s[:4] in _EXT_PREFIXES and strip_extended(s) == Path(s)


def norm_part(part: str) -> str:
    """경로 조각 하나의 비교용 값."""
    part = unicodedata.normalize("NFC", os.path.normcase(part))
    return part.rstrip(". ") or part  # 윈도우는 "원본."·"원본 "을 "원본"으로 본다


def norm_parts(path, resolve: bool = True) -> tuple[str, ...]:
    """비교용 경로 조각. resolve(없는 폴더도 됨) + 대소문자·유니코드 정규화 + 끝의 점·공백 제거.
    `..`, 슬래시 방향, 대소문자가 달라도 같은 곳이면 같은 값이 나온다.
    resolve=False면 링크를 따라가지 않고 절대 경로로만 만든다."""
    p = strip_extended(path)
    resolved = p.resolve(strict=False) if resolve else Path(os.path.abspath(p))
    resolved = strip_extended(resolved)
    return tuple(norm_part(part) for part in resolved.parts)


def relative_parts(path, base, resolve: bool = True) -> tuple[str, ...] | None:
    """path가 base 안(또는 base 자신)이면 base 이후 조각(비교용 정규화본), 아니면 None."""
    p, b = norm_parts(path, resolve), norm_parts(base)
    if p[: len(b)] != b:
        return None
    return p[len(b):]


def job_of(path: Path) -> str | None:
    """경로가 jobs_dir()/<작업>/… 안이면 <작업> 폴더 이름, 아니면 None."""
    rel = relative_parts(path, jobs_dir())
    if rel is None or len(rel) < 2:
        return None
    resolved = strip_extended(Path(strip_extended(path)).resolve(strict=False))
    return resolved.parts[len(Path(jobs_dir()).resolve(strict=False).parts)]
