"""작업 폴더 도구(묶음 core): 작업/NN_이름/{원본,결과,참고}."""

import datetime
import hashlib
import json
import inspect
import os
import re
import shutil
import stat
import unicodedata
from collections import Counter
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from . import guards, paths
from .guards import GuardError
from .results import logged

GROUP = "core"

# os.startfile이 실행해 버리는 종류(.exe .bat .lnk 등)는 막고, 문서·그림만 연다
OPENABLE = {".hwpx", ".hwp", ".pdf", ".md", ".txt", ".docx", ".xlsx", ".pptx",
            ".png", ".jpg", ".jpeg", ".gif", ".html", ".htm"}
NO_SCREEN = "이 컴퓨터에서는 화면에 파일을 열 수 없어요(Windows에서만 열어 줘요)"

SUBDIRS = ("원본", "결과", "참고")
SHOW_LIMIT = 30  # job_files가 폴더마다 해시까지 보여 줄 최근 파일 수(나머지는 개수만)
_FORBIDDEN = re.compile(r'[\\/:*?"<>|]')  # tools/new-job.ps1과 같은 규칙


def can_open_on_screen() -> bool:
    """사용자 화면에 파일을 열 수 있는지(os.startfile은 Windows에만 있다. 리눅스 서버에는 화면이 없다)."""
    return hasattr(os, "startfile")


def _clean_name(name: str) -> str:
    """new-job.ps1과 같다: 금지 글자를 빼고, 공백을 하나로, 앞뒤 공백과 끝의 점을 뺀다."""
    return re.sub(r"\s+", " ", _FORBIDDEN.sub("", name)).strip().rstrip(".")


def _job_dirs() -> list[Path]:
    try:
        return sorted(d for d in paths.jobs_dir().iterdir() if d.is_dir())
    except OSError:
        return []


def _number(name: str) -> int | None:
    m = re.match(r"^(\d+)_", name)
    return int(m.group(1)) if m else None


def resolve_job(job: str) -> Path:
    """"5", "05", 폴더 이름 전체, 작업 폴더 안의 절대 경로를 받아 작업 폴더를 돌려준다."""
    dirs = _job_dirs()
    names = ", ".join(d.name for d in dirs) or "(아직 없어요)"
    text = str(job).strip()
    found: list[Path] = []
    if text.isdigit():
        found = [d for d in dirs if _number(d.name) == int(text)]
    elif os.path.isabs(text):
        rel = paths.relative_parts(text, paths.jobs_dir())
        if rel:
            found = [d for d in dirs if paths.norm_part(d.name) == rel[0]]
    else:
        want = unicodedata.normalize("NFC", text)
        found = [d for d in dirs if unicodedata.normalize("NFC", d.name) == want]
    if len(found) == 1:
        return found[0]
    why = "여러 작업이 걸려요" if found else "그 작업을 찾지 못했어요"
    raise FileNotFoundError(f"{why}: '{job}'. 작업 목록: {names}")


def _plain(path: Path) -> bool:
    try:
        info = path.lstat()
        return not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400)
    except OSError:
        return False


# P2S-Job-1.0.0.zip 검증값. 설치 기록과 파일이 함께 바뀌어도 신뢰하지 않는다.
_JOB_HASHES = {
    "SKILL.md": "6c94e030995e7b3bdaf250317c47845802b83a52bc728bad345458389f30dd7a",
    "job.sh": "d0e92044345ebea1bb5ac6697ba91020377fdd7e47b780b05351bb3a875f4872",
    "p2s-snap.sh": "5de5cbd3c1a11e90413d12660ac0a67e5e7973eb3e30a7d3604fb0ca953f98c1",
}


def coordinator_enabled() -> bool:
    """P2S Job 1.0 설치 상태만 확인한다. 외부 명령이나 Git 별칭을 실행하지 않는다."""
    kit = paths.kit_root()
    if paths.jobs_dir() != kit / "작업":
        return False
    home = kit / ".git" / "p2s-job-handoff"
    manifest = home / "installed.json"
    skill = paths.skills_dir() / "p2s-agent-coordinator-handoff" / "SKILL.md"
    hashes = _JOB_HASHES
    if skill.is_file() and _plain(skill) and _plain(skill.parent) and skill.stat().st_size<=1024*1024:
        current = "8795efae1a3f7b2adb4fec06bb38787af44d13d7bc4c5586897548053d201afb"
        hashes = dict(hashes, **{"SKILL.md":current if hashlib.sha256(skill.read_bytes()).hexdigest()==current else "b5dd9107e82425df73b3da12a8f119ac54ccdd19b3a4d78680802c3c35df05a4"})
    else:
        skill = paths.skills_dir() / "p2s-job-handoff" / "SKILL.md"
    try:
        for f in (manifest, home / "job.sh", home / "p2s-snap.sh", skill):
            if not f.is_file() or not all(_plain(p) for p in (f, *f.parents) if kit in p.parents):
                return False
            if f.stat().st_size > 1024 * 1024:
                return False
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        return (data["id"] == "p2s-job-handoff" and data["version"] == "1.0.0"
                and all(hashlib.sha256(f.read_bytes()).hexdigest() == hashes[f.name]
                        == data["hashes"][f.name].lower()
                        for f in (home / "job.sh", home / "p2s-snap.sh", skill)))
    except (ValueError, TypeError, AttributeError, OSError, KeyError, RecursionError):
        return False


@logged("job_list")
def job_list() -> dict:
    """작업 폴더 이름과 경로만 보여 줘요."""
    jobs = [{"name": d.name, "path": str(d)} for d in _job_dirs()]
    return {"ok": True, "summary": f"작업이 {len(jobs)}개 있어요", "jobs": jobs}


@logged("job_new")
def job_new(name: str) -> dict:
    """사용자가 새 작업을 만들어 달라고 할 때 작업 폴더를 만들어요. 번호는 기존 최대 번호에 1을 더하고 원본/결과/참고 폴더를 함께 만들어요."""
    clean = _clean_name(name)
    if not clean:
        return {"ok": False, "summary": f"작업 이름으로 쓸 글자가 없어요: '{name}'"}
    paths.jobs_dir().mkdir(parents=True, exist_ok=True)
    numbers = [n for n in (_number(d.name) for d in _job_dirs()) if n is not None]
    number = max(numbers, default=0) + 1
    for _ in range(50):  # 동시에 만들어 같은 번호를 잡으면 다음 번호로
        job = paths.jobs_dir() / f"{number:02d}_{clean}"
        try:
            job.mkdir(exist_ok=False)
            break
        except FileExistsError:
            number += 1
    else:
        raise ValueError("작업 번호를 잡지 못했어요. 잠시 뒤 다시 해 주세요")
    for sub in SUBDIRS:
        (job / sub).mkdir(parents=True, exist_ok=True)
    return {"ok": True, "summary": f"작업 폴더를 만들었어요: {job.name}", "name": job.name, "path": str(job)}


def _mtime_text(ns: int) -> str:
    return datetime.datetime.fromtimestamp(ns / 1e9).strftime("%Y-%m-%d %H:%M:%S")


def _walk_files(d: Path) -> list[tuple[int, int, Path]]:
    """d 아래 하위 폴더까지 모든 파일의 (수정시각 ns, 크기, 경로). 링크된 폴더 안으로는 들어가지 않는다."""
    found = []
    for root, _dirs, names in os.walk(d):
        for name in names:
            p = Path(root) / name
            try:
                st = p.stat()
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                found.append((st.st_mtime_ns, st.st_size, p))
    return found


@logged("job_files")
def job_files(job: str, show_all: bool = False) -> dict:
    """작업의 원본/결과/참고 파일을 크기·수정시각·SHA256 앞 12자리와 함께 새로 고친 순서로 보여 줘요. 사용자가 중간에 고쳤는지 볼 때 써요.
    하위 폴더 안까지 보고, 그 파일은 `01_지난해 자료/파일.pdf`처럼 폴더 이름을 붙여요. 하위 폴더별 개수는 `folders`에 있어요.
    폴더마다 최근 30개만 보여 줘요. 전부 보려면 show_all을 켜요."""
    jd = resolve_job(job)
    out: dict = {"ok": True, "job": jd.name, "summary": "", "counts": {}, "folders": {}}
    cut = []
    for sub in SUBDIRS:
        d = jd / sub
        found = sorted(_walk_files(d), key=lambda r: r[0], reverse=True) if d.is_dir() else []
        shown = found if show_all else found[:SHOW_LIMIT]
        rows = []
        for ns, size, p in shown:
            sha = guards.cached_sha256(p)
            rows.append({"name": p.relative_to(d).as_posix(), "size": size, "mtime": _mtime_text(ns),
                         "sha12": sha[:12] if sha else None})
        out[sub] = rows
        out["counts"][sub] = len(found)
        nested = Counter(p.relative_to(d).parts[0] for _, _, p in found if len(p.relative_to(d).parts) > 1)
        if nested:
            out["folders"][sub] = dict(sorted(nested.items()))
        if len(shown) < len(found):
            cut.append(f"{sub} {len(found)}개 중 최근 {len(shown)}개")
    counts = ", ".join(f"{sub} {n}" for sub, n in out["counts"].items())
    out["summary"] = f"{jd.name}: 파일 {sum(out['counts'].values())}개({counts})"
    if cut:
        out["summary"] += f". {', '.join(cut)}만 보여요. 전부 보려면 show_all을 켜요"
    return out


@logged("next_version_path")
def next_version_path(job: str, title: str, ext: str = "hwpx", date: str | None = None) -> dict:
    """결과 폴더에 새로 저장할 파일 이름(YYYYMMDD_제목_vN.확장자)을 정해 줘요. 기존 파일 중 가장 큰 N에 1을 더해서 덮어쓰지 않아요."""
    jd = resolve_job(job)
    clean = _clean_name(title)
    if not clean:
        raise ValueError(f"제목으로 쓸 글자가 없어요: '{title}'")
    ext = ext.strip().lstrip(".")
    if not ext or _FORBIDDEN.search(ext) or "." in ext:
        raise ValueError(f"확장자가 올바르지 않아요: '{ext}'")
    date = date or datetime.date.today().strftime("%Y%m%d")
    if not re.fullmatch(r"\d{8}", date):
        raise ValueError(f"날짜는 YYYYMMDD 여덟 자리로 써 주세요: '{date}'")
    pattern = re.compile(rf"^\d{{8}}_{re.escape(clean)}_v(\d+)", re.IGNORECASE)
    best = 0
    results = jd / "결과"
    if results.is_dir():
        for p in results.iterdir():
            m = pattern.match(p.stem)
            if m:
                best = max(best, int(m.group(1)))
    version = best + 1
    path = guards.check_output(results / f"{date}_{clean}_v{version}.{ext}")
    return {"ok": True, "path": str(path), "version": version,
            "summary": f"새 파일 이름은 {path.name} 이에요"}


@logged("read_handoff")
def read_handoff(job: str) -> dict:
    """선택한 업무의 Coordinator 메모만 읽어요. 파일 상태와 이어가기는 p2s-agent-coordinator의 resume_job으로 확인하세요."""
    if not coordinator_enabled():
        return {"ok": False, "summary": "선택 기능을 확인하고 MCP를 다시 연결하세요."}
    jd = resolve_job(job)
    number = _number(jd.name)
    if number is None or number > 99 or not jd.name.startswith(f"{number:02d}_") or resolve_job(str(number)) != jd:
        return {"ok": False, "summary": "업무 번호를 확인하세요."}
    state = jd / ".p2s-job"
    f = state / "current"
    if not all(_plain(p) for p in (paths.jobs_dir(), jd, state, f)) or not f.is_file():
        return {"ok": False, "summary": "읽을 수 있는 현재 인계가 없어요."}
    if f.stat().st_nlink != 1:
        return {"ok": False, "summary": "연결된 파일은 읽지 않아요."}
    with f.open("rb") as stream:
        line = stream.readline(1602)
    try:
        memo = line.rstrip(b"\n").decode("utf-8")
    except UnicodeDecodeError:
        return {"ok": False, "summary": "인계 형식을 확인하세요."}
    if not line.endswith(b"\n") or not 1 <= len(memo) <= 400 or any(ord(c) < 32 for c in memo):
        return {"ok": False, "summary": "인계 형식을 확인하세요."}
    return {"ok": True, "text": memo, "requires_start": True,
            "summary": f"메모 조회 전용. p2s-agent-coordinator의 resume_job(job=\"{number:02d}\")으로 최신 파일을 확인하세요."}


def _open_copy(src: Path) -> Path:
    """이름에 ·가 든 파일은 사본을 열어요(한글이 이 글자가 든 이름을 못 열 수 있어서)."""
    job = paths.job_of(src)
    num = _number(job) if job else None
    m = re.search(r"_v(\d+)(?:_|$)", src.stem)
    base = f"{num:02d}" if num is not None else "misc"
    base += f"_v{m.group(1)}" if m else "_doc"
    d = paths.mcp_dir() / "open"
    d.mkdir(parents=True, exist_ok=True)
    suffix = src.suffix
    n = 1
    while True:
        dest = d / (f"{base}{suffix}" if n == 1 else f"{base}_{n}{suffix}")
        try:
            out = open(dest, "xb")  # 있으면 덮어쓰지 않고 다음 번호로
        except FileExistsError:
            n += 1
            continue
        with out, open(src, "rb") as f:
            shutil.copyfileobj(f, out)
        return dest


@logged("open_for_user")
def open_for_user(path: str) -> dict:
    """사용자가 열어 달라고 할 때만 파일을 사용자 화면에서 열어요. 이름에 가운뎃점(·)이 있으면 사본을 열어요."""
    src = paths.strip_extended(path)
    if not src.is_file():
        raise FileNotFoundError(f"파일이 없어요: {path}")
    if src.suffix.lower() not in OPENABLE:
        raise GuardError(f"이 종류의 파일은 열 수 없어요: {src.name}")
    if not can_open_on_screen():
        return {"ok": False, "summary": f"{NO_SCREEN}. 파일 위치: {src}"}
    if "·" in src.name:
        target = _open_copy(src)
        note = f"사본을 열었어요. 거기서 고치면 사본에 저장돼요: {target}"
    else:
        target, note = src, f"열었어요: {src.name}"
    os.startfile(str(target))
    return {"ok": True, "summary": note, "opened": str(target)}


def register(mcp: FastMCP) -> None:
    """작업 폴더 도구를 단다(묶음 core)."""
    for fn in (job_list, job_new, job_files, next_version_path, open_for_user):
        mcp.add_tool(fn, description=inspect.cleandoc(fn.__doc__))
    if coordinator_enabled():
        mcp.add_tool(read_handoff, description=inspect.cleandoc(read_handoff.__doc__))
