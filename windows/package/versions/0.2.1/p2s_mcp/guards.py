"""쓰기 규칙 검사와 실행 전후 대조. 원본/에는 쓰지 않고, 있는 파일은 덮어쓰지 않는다."""

import hashlib
import json
import os
import stat
import uuid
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
    target = paths.strip_extended(path)
    jobs = paths.jobs_dir()
    # 링크를 따라간 경로와 따라가지 않은 경로 둘 다 본다(원본 자체가 링크여도 걸린다)
    for resolve in (True, False):
        rel = paths.relative_parts(target, jobs, resolve)
        if rel is not None and len(rel) >= 2 and rel[1] == ORIGINAL:
            return True
    # 이름이 달라 보여도(UNC, 링크, 짧은 이름) 같은 폴더면 원본이다
    originals = original_dirs()
    absolute = Path(os.path.abspath(target))
    for ancestor in (absolute, *absolute.parents):
        if not ancestor.exists():
            continue
        for orig in originals:
            try:
                if os.path.samefile(ancestor, orig):
                    return True
            except OSError:
                continue
        # 원본 폴더가 아직 없어도, 작업 폴더 묶음과 같은 곳을 지나면 그 아래 조각으로 판단한다
        try:
            if os.path.samefile(ancestor, jobs):
                rel = absolute.relative_to(ancestor).parts
                if len(rel) >= 2 and paths.norm_part(rel[1]) == ORIGINAL:
                    return True
        except (OSError, ValueError):
            continue
    return False


def check_output(path: str | Path) -> Path:
    if paths.is_unsupported_extended(path):
        raise GuardError(f"이런 형식의 경로는 쓸 수 없어요: {path}")
    target = paths.strip_extended(path)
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
    kind: Literal["changed", "removed", "added"]  # added는 원본 폴더 안의 새 파일일 때만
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


def _cache_file() -> Path:
    return paths.mcp_dir() / "hash_cache.json"


def _load_cache() -> dict[str, dict]:
    """해시 캐시. 없거나 깨졌으면 빈 캐시로 시작한다."""
    try:
        data = json.loads(_cache_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_cache(cache: dict[str, dict]) -> None:
    """임시 파일에 쓴 뒤 바꿔치기한다. 마지막에 쓴 쪽이 이기고, 실패해도 조용히 넘어간다."""
    tmp = None
    try:
        target = _cache_file()
        tmp = target.with_name(f"{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
    except OSError:
        if tmp is not None:
            try:
                tmp.unlink()
            except OSError:
                pass


def _entry(path: Path, cached: dict | None = None) -> _Entry | None:
    """파일이 아니거나 상태를 못 읽으면 None. 내용을 못 읽으면 sha만 None.
    cached의 크기·수정시각이 같으면 해시를 다시 구하지 않는다."""
    try:
        st = path.stat()
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    if (isinstance(cached, dict) and cached.get("size") == st.st_size
            and cached.get("mtime_ns") == st.st_mtime_ns and isinstance(cached.get("sha256"), str)):
        return _Entry(path, st.st_size, st.st_mtime_ns, cached["sha256"])
    try:
        sha = _sha256(path)
    except OSError:
        sha = None
    return _Entry(path, st.st_size, st.st_mtime_ns, sha)


def cached_sha256(path: str | Path) -> str | None:
    """SHA256. 해시 캐시에 크기·수정시각이 같은 기록이 있으면 파일을 다시 읽지 않고, 없으면 구해서 캐시에 더한다.
    파일이 아니거나 읽지 못하면 None."""
    p = Path(path)
    ckey = "/".join(_key(p))
    cache = _load_cache()
    entry = _entry(p, cache.get(ckey))
    if entry is None or entry.sha is None:
        return None
    record = {"size": entry.size, "mtime_ns": entry.mtime_ns, "sha256": entry.sha}
    if cache.get(ckey) != record:
        cache[ckey] = record
        _save_cache(cache)
    return entry.sha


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
        old_cache = _load_cache()
        new_cache: dict[str, dict] = {}
        for p in candidates:
            key = _key(p)
            if key in snap.files:
                continue
            ckey = "/".join(key)
            entry = _entry(p, old_cache.get(ckey))
            if entry is None:
                continue
            snap.files[key] = entry
            if entry.sha is not None:
                new_cache[ckey] = {"size": entry.size, "mtime_ns": entry.mtime_ns, "sha256": entry.sha}
        if new_cache != old_cache:
            _save_cache(new_cache)
        return snap

    def diff(self, after: "Snapshot") -> list[Change]:
        """before(self)에 있던 파일 중 바뀐 것과 사라진 것, 그리고 원본 폴더 안에 새로 생긴 파일.
        원본 밖의 새 파일은 보고하지 않는다(도구가 만드는 출력이 그렇다)."""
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
        for key, new in after.files.items():
            if key not in self.files and is_in_original(new.path):
                changes.append(Change(new.path, "added", True))
        return changes
