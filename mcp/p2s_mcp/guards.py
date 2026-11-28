"""쓰기 규칙 검사와 실행 전후 대조. 원본/에는 쓰지 않고, 있는 파일은 덮어쓰지 않는다."""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Literal

from . import paths

ORIGINAL = "원본"


class GuardError(Exception):
    """메시지는 사용자에게 그대로 보여 줄 한국어."""


def original_dirs() -> list[Path]:
    """jobs_dir()/*/원본 중 실제로 있는 폴더."""
    jobs = paths.jobs_dir()
    try:
        return sorted(d / ORIGINAL for d in jobs.iterdir() if (d / ORIGINAL).is_dir())
    except OSError:
        return []


def is_in_original(path: str | Path) -> bool:
    """어느 작업의 원본/ 안(또는 그 폴더 자신)이면 True. 폴더가 아직 없어도 판단한다."""
    rel = paths.relative_parts(path, paths.jobs_dir())
    return rel is not None and len(rel) >= 2 and rel[1] == ORIGINAL


def check_output(path: str | Path) -> Path:
    target = Path(path)
    if is_in_original(target):
        raise GuardError(f"원본 폴더에는 쓰지 않아요: {target}")
    resolved = target.resolve(strict=False)
    if resolved.exists():
        raise GuardError(
            f"이미 있는 파일은 덮어쓰지 않아요: {resolved} 새 이름은 next_version_path 도구로 받으세요")
    return resolved


@dataclass
class Change:
    path: Path
    kind: Literal["changed", "removed"]
    in_original: bool


@dataclass
class _Entry:
    path: Path
    size: int
    mtime_ns: int
    sha: str | None  # 읽지 못했으면 None


def _key(path: Path) -> tuple[str, ...]:
    return paths.norm_parts(path)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _entry(path: Path) -> _Entry | None:
    """파일이 아니거나 상태를 못 읽으면 None. 내용을 못 읽으면 sha만 None."""
    try:
        st = path.stat()
    except OSError:
        return None
    if not path.is_file():
        return None
    try:
        sha = _sha256(path)
    except OSError:
        sha = None
    return _Entry(path, st.st_size, st.st_mtime_ns, sha)


class Snapshot:
    """jobs_dir() 아래 모든 파일과 extra 파일의 크기·수정시각·SHA256 기록."""

    def __init__(self) -> None:
        self.files: dict[tuple[str, ...], _Entry] = {}

    @property
    def unreadable(self) -> list[Path]:
        """내용을 읽지 못해 해시가 없는 파일."""
        return [e.path for e in self.files.values() if e.sha is None]

    @classmethod
    def take(cls, extra: Iterable[str | Path] = ()) -> "Snapshot":
        snap = cls()
        candidates: list[Path] = []
        jobs = paths.jobs_dir()
        if jobs.is_dir():
            for root, _dirs, names in os.walk(jobs, onerror=lambda _e: None):
                candidates.extend(Path(root) / n for n in names)
        candidates.extend(Path(p) for p in extra)
        for p in candidates:
            key = _key(p)
            if key in snap.files:
                continue
            entry = _entry(p)
            if entry is not None:
                snap.files[key] = entry
        return snap

    def diff(self, after: "Snapshot") -> list[Change]:
        """before(self)에 있던 파일 중 바뀐 것과 사라진 것. 새 파일은 보고하지 않는다."""
        changes: list[Change] = []
        for key, old in self.files.items():
            new = after.files.get(key)
            if new is None:
                changes.append(Change(old.path, "removed", is_in_original(old.path)))
                continue
            if (old.size, old.mtime_ns) == (new.size, new.mtime_ns):
                continue
            if old.sha is not None and new.sha is not None and old.sha == new.sha:
                continue  # 시각만 바뀌고 내용은 같다
            changes.append(Change(new.path, "changed", is_in_original(new.path)))
        return changes
