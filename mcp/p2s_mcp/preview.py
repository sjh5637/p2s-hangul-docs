"""미리보기 창의 상태 파일(state.json·state.js)과 쪽 그림을 만든다. 이 폴더는 MCP가 혼자 쓴다."""

import datetime
import json
import os
import re
import shutil
import time
from pathlib import Path

import pymupdf
from PIL import Image, ImageChops

from . import pagefit, paths
from .jobs import resolve_job
from .preview_layout import MM, assign_doc_numbers, hwpx_table_heads, page_layout

KEEP = 10
ZOOM = 3.2  # 쪽 그림 정밀도. 미리보기에서 250% 안팎까지 확대해도 칸 안 작은 글자가 또렷하다
STATIC_DIR = Path(__file__).parent / "preview_static"
STATIC_FILES = ("index.html", "app.js")


def preview_dir(job: str) -> Path:
    return paths.runtime_dir() / "미리보기" / resolve_job(job).name


def label_of(path: Path) -> str:
    m = re.search(r"_v(\d+)", Path(path).name)
    return f"v{m.group(1)}" if m else Path(path).stem[:20]


def _replace(tmp: Path, dest: Path) -> None:
    for attempt in range(10):
        try:
            os.replace(tmp, dest)
            return
        except PermissionError:  # 브라우저가 잠깐 읽는 중일 때
            if attempt == 9:
                raise
            time.sleep(0.05)


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    _replace(tmp, path)


def _write_state(out: Path, state: dict) -> None:
    data = json.dumps(state, ensure_ascii=False)
    _atomic_write(out / "state.json", data)
    _atomic_write(out / "state.js", "window.__previewState = " + data + ";")


def _read_state(out: Path) -> dict | None:
    try:
        return json.loads((out / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ensure_page(job: str) -> Path:
    """정적 화면 파일을 미리보기 폴더에 복사하고 index.html 경로를 돌려준다. 패키지에 파일이 없으면 아무것도 안 한다."""
    out = preview_dir(job)
    out.mkdir(parents=True, exist_ok=True)
    if STATIC_DIR.is_dir():
        for name in STATIC_FILES:
            s, d = STATIC_DIR / name, out / name
            if s.is_file() and (not d.is_file() or d.read_bytes() != s.read_bytes()):
                shutil.copyfile(s, d)
    return out / "index.html"


def set_status(job: str, status: str, note: str | None = None, timer: bool = False) -> None:
    out = preview_dir(job)
    out.mkdir(parents=True, exist_ok=True)
    st = _read_state(out) or {"seq": 0, "pub_seq": 0, "label": None, "title": "", "time": None,
                              "pages": [], "marks": [], "prev_label": None, "prev_count": None,
                              "note": ""}
    st["seq"] = st.get("seq", 0) + 1
    st["status"] = status
    if note is not None:
        st["note"] = note
    st["status_since"] = int(time.time() * 1000) if timer else None
    _write_state(out, st)


def reset_stale_timer(job: str, status: str, max_age: float) -> bool:
    """흐른 시간을 재는 상태가 max_age초보다 오래됐으면 status로 바꾸고 시계를 끈다(둘째 줄 note는 그대로).
    확인 중에 세션이 끊겨 끝 훅이 돌지 못했을 때 "확인 중 (N분째)"가 끝없이 이어지지 않게 한다. 바꿨으면 True."""
    st = _read_state(preview_dir(job))
    since = st.get("status_since") if isinstance(st, dict) else None
    if not isinstance(since, (int, float)) or time.time() * 1000 - since <= max_age * 1000:
        return False
    set_status(job, status)
    return True


def _changed(prev_png: Path, new_png: Path) -> str:
    try:
        with Image.open(prev_png) as a0, Image.open(new_png) as b0:
            a, b = a0.convert("L"), b0.convert("L")
    except OSError:
        return "changed"
    if a.size != b.size:
        return "changed"
    diff = ImageChops.difference(a, b).point(lambda v: 255 if v > 40 else 0)
    return "changed" if diff.getbbox() else ""


def _prune(out: Path) -> None:
    folders = sorted(p for p in out.iterdir() if p.is_dir() and re.fullmatch(r"s\d{3,}", p.name))
    for old in folders[:-KEEP]:
        shutil.rmtree(old, ignore_errors=True)


def publish(job: str, pdf: Path, hwpx: Path | None, label: str, title: str) -> dict:
    out = preview_dir(job)
    out.mkdir(parents=True, exist_ok=True)
    before = {p.name for p in out.iterdir() if p.is_dir()}
    try:
        return _publish(job, out, pdf, hwpx, label, title)
    except BaseException:
        for p in out.iterdir():  # 실패한 판이 남긴 쪽 그림 폴더는 지운다
            if p.is_dir() and p.name not in before:
                shutil.rmtree(p, ignore_errors=True)
        raise


def _publish(job: str, out: Path, pdf: Path, hwpx: Path | None, label: str, title: str) -> dict:
    ensure_page(job)
    prev = _read_state(out)
    if prev and not prev.get("pub_seq"):
        prev = None  # 지금 하는 일만 적어 둔 상태. 아직 올린 판이 아니다
    status_prev = _read_state(out)
    pub_seq = (prev.get("pub_seq", 0) if prev else 0) + 1
    existing = [int(p.name[1:]) for p in out.iterdir() if p.is_dir() and re.fullmatch(r"s\d{3,}", p.name)]
    pub_seq = max([pub_seq, *[n + 1 for n in existing]])
    vdir = out / f"s{pub_seq:03d}"
    vdir.mkdir()

    pages = []
    with pymupdf.open(pdf) as doc:
        for i, page in enumerate(doc, 1):
            name = f"p{i}.png"
            page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM)).save(vdir / name)
            pages.append({"no": i, "src": f"{vdir.name}/{name}", "room_mm": None,
                          "w_mm": round(page.rect.width * MM, 1), "h_mm": round(page.rect.height * MM, 1),
                          **page_layout(page)})

    heads = []
    if hwpx is not None:
        try:
            heads = hwpx_table_heads(hwpx)
        except Exception:
            heads = []
        try:
            rooms = pagefit.room_by_page(pdf, hwpx)
        except Exception:
            rooms = []
        for p, r in zip(pages, rooms):
            p["room_mm"] = r
    assign_doc_numbers(pages, heads)

    prev_pages = prev["pages"] if prev else []
    marks = []
    for i, p in enumerate(pages):
        if not prev:
            marks.append("")
        elif i >= len(prev_pages):
            marks.append("new")
        else:
            marks.append(_changed(out / prev_pages[i]["src"], out / p["src"]))

    state = {
        "seq": (status_prev.get("seq", 0) if status_prev else 0) + 1,
        "pub_seq": pub_seq,
        "label": label,
        "title": title,
        "time": datetime.datetime.now().strftime("%H:%M:%S"),
        "status": status_prev.get("status", "") if status_prev else "",
        "note": status_prev.get("note", "") if status_prev else "",
        "status_since": status_prev.get("status_since") if status_prev else None,
        "pages": pages,
        "marks": marks,
        "prev_label": prev.get("label") if prev else None,
        "prev_count": len(prev_pages) if prev else None,
    }
    _write_state(out, state)
    _prune(out)
    return state
