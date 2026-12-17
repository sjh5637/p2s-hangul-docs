"""검증 도구(p2s-hangul-verify 스킬). 키트 스크립트를 runner로 돌리고 결과를 정리한다. 묶음 core.

verify_all은 스킬 SKILL.md의 "검증 순서" 1~6과 "보고" 모양을 따른다. 돌리지 않은 검사는 "미확인"으로 적는다.
한글 COM은 hwp.py(=hwp_com.py)로만 다루고, 한글 잠금 안에서 한 번에 하나만 돌린다.
"""

import hashlib
import inspect
import json
import re
import time
from dataclasses import replace
from pathlib import Path
from typing import Annotated

import pymupdf
from mcp.server.fastmcp import FastMCP, Image
from pydantic import Field

from . import guards, pagefit, paths, preview, runner
from .com_lock import HangulBusy, HangulUnavailable, hangul_lock, require_hangul
from .guards import GuardError
from .results import from_run, logged, sha12
from .toolkit import TRIMMED_NOTE, input_path, resolve_path, run_kit

GROUP = "core"

VERIFY = "p2s-hangul-verify/scripts"
DOCTOR = f"{VERIFY}/hwpx_doctor.py"
HWP = f"{VERIFY}/hwp.py"
RENDER = f"{VERIFY}/render.py"
CHECK_PDF = f"{VERIFY}/check_pdf.py"
TEXTDIFF = f"{VERIFY}/textdiff.py"
DUMP_TABLES = f"{VERIFY}/dump_tables.py"
HWP_COM = f"{VERIFY}/hwp_com.py"  # 스크립트로 돌리지 않는다. _module_cleanup.py가 import한다

# 이 모듈이 스크립트마다 넘기는 옵션(skills_dir() 기준 경로). 스크립트 옵션이 바뀌면 동기화 시험이 알려 준다.
SCRIPT_OPTIONS: dict[str, set[str]] = {
    DOCTOR: {"--json"},
    HWP: set(),
    RENDER: set(),
    CHECK_PDF: {"--words", "--from-page", "--src", "-v"},
    TEXTDIFF: set(),
    DUMP_TABLES: {"--fill"},
}

# hwp.py는 스스로 300초에서 끊고 숨은 한글·보안 모듈을 정리한다. 여기서 먼저 끊으면 그 정리를 건너뛰므로
# 그보다 길게, MCP 클라이언트 제한(600초)보다는 짧게 둔다.
HANGUL_TIMEOUT = 420
DOCTOR_TIMEOUT = 120
MAX_IMAGES = 4
UNCHECKED = "미확인"
TODO = "바뀐 쪽 그림(pngs)은 직접 열어 보세요"
STEP_NAMES = {"hangul": "한글로 열기", "render": "쪽 그림", "check_pdf": "글자 검사", "text_diff": "글 대조"}
HWPX_ONLY = "한글로 여는 검사는 .hwpx만 받아요. .hwp는 먼저 hangul_convert로 .hwpx 복사본을 만들어 주세요"
_CLEANUP = Path(__file__).with_name("_module_cleanup.py")
_PNG_NAME = re.compile(r"p\d+\.png", re.IGNORECASE)
_RENDER_LINE = re.compile(r"page (\d+): content ends at ([\d.]+)% of page height")


# ---- 미리보기 훅 ----
# 작업 폴더 안 파일만 부른다(_hangul이 정한다). 여기서 난 예외는 _call_hook이 경고로 바꾼다.

def _job_title(job: str) -> str:
    """작업 폴더 이름에서 앞 번호를 뺀 것(01_계획서 → 계획서)."""
    return re.sub(r"^\d+_", "", job) or job


def _short(summary) -> str:
    """미리보기 첫 줄에 넣을 짧은 실패 이유. 덧붙인 말(· 뒤)은 뺀다."""
    text = str(summary or "한글 확인을 마치지 못했어요")
    text = text.removeprefix("⚠ ").split(" · ")[0].strip()
    return text if len(text) <= 80 else text[:80] + "…"


def on_verify_start(job: str, src: Path) -> None:
    """작업 폴더 안 파일을 한글로 열기 시작할 때 부른다. 에이전트가 적어 둔 둘째 줄(note)은 그대로 둔다."""
    preview.set_status(job, "한글로 열어 확인 중", note=None, timer=True)


def on_verify_done(job: str, src: Path, result: dict) -> None:
    """작업 폴더 안 파일의 한글 확인이 끝났을 때(성공·실패 모두) 부른다. 성공하면 그 PDF로 새 판을 올린다."""
    if not (result.get("ok") and result.get("pdf")):
        preview.set_status(job, f"실패 — {_short(result.get('summary'))}")
        return
    label = preview.label_of(src)
    try:
        state = preview.publish(job, Path(result["pdf"]), src, label, _job_title(job))
    except Exception:
        preview.set_status(job, f"실패 — {label} 미리보기 그림을 만들지 못했어요")
        raise
    pages = result.get("pages") or len(state["pages"])
    preview.set_status(job, f"확인 끝 — {label} · 쪽수 {pages}")


# ---- 공통 ----

def _json(text: str):
    """스크립트가 찍은 JSON(전체 또는 마지막 줄). 못 읽으면 None."""
    text = text.strip()
    for candidate in (text, text.splitlines()[-1] if text else ""):
        try:
            return json.loads(candidate)
        except ValueError:
            continue
    return None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _note_full(run: runner.RunResult, summary: str, extra: dict) -> str:
    """결과에 보여 주는 출력이 길어 잘렸으면 전체 출력 파일(full_output)을 extra에 넣고 summary에 알린다."""
    if run.stdout_file:
        extra["full_output"] = run.stdout_file
        return f"{summary}. {TRIMMED_NOTE}"
    return summary


def _page_count(pdf: Path) -> int | None:
    try:
        with pymupdf.open(pdf) as doc:
            return doc.page_count
    except Exception:  # noqa: BLE001  PDF를 못 읽으면 쪽수 없음으로 알린다
        return None


def _call_hook(hook, *args) -> str | None:
    """미리보기 훅을 부른다. 미리보기가 안 돼도 검증 결과는 돌려주므로, 실패하면 경고 문구만 돌려준다."""
    try:
        hook(*args)
    except Exception as e:  # noqa: BLE001
        return f"미리보기를 바꾸지 못했어요: {e}"
    return None


# ---- 정적 검사 ----

def _doctor(src: Path) -> dict:
    run = run_kit(DOCTOR, [src, "--json"], timeout=DOCTOR_TIMEOUT)
    data = _json(runner.full_stdout(run))
    items = data.get("items") if isinstance(data, dict) else None
    errors = data.get("errors") if isinstance(data, dict) else None
    extra = {"findings": items, "errors": errors}
    if items is None:
        summary = _note_full(run, "정적 검사 결과를 읽지 못했어요", extra)
    elif errors:
        codes = ", ".join(i.get("code", "?") for i in items if i.get("level") == "ERROR")
        summary = f"정적 검사 ERROR {errors}종({codes}). 한글로 열기 전에 고쳐야 해요"
    else:
        summary = "정적 검사 OK" + (f"(경고 {len(items)}종)" if items else "")
    shown = replace(run, stdout="") if items is not None else run  # 결과는 findings에 담았다
    return from_run(shown, summary, **extra)


# ---- 한글로 열기·바꾸기 ----

def _workdir(src: Path, tag: str) -> Path:
    """runtime_dir()/hwp/<작업 또는 misc>/<파일 이름 앞 40자>_<tag><NN>. NN은 있는 것 중 가장 큰 번호 + 1."""
    base = paths.runtime_dir() / "hwp" / (paths.job_of(src) or "misc")
    stem = src.stem[:40]
    pattern = re.compile(re.escape(stem) + "_" + tag + r"(\d+)", re.IGNORECASE)
    numbers = [int(m.group(1)) for d in (base.iterdir() if base.is_dir() else ())
               if (m := pattern.fullmatch(d.name))]
    return base / f"{stem}_{tag}{max(numbers, default=0) + 1:02d}"


def _cleanup_module() -> str:
    """보안 모듈 값이 남았으면 키트의 hwp_com.unregister_module()로 지운다. 한글 잠금을 쥔 채로만 부른다
    (잠금을 쥐고 있으니 다른 한글 작업이 도는 중이 아니다). 한글(Hwp.exe)은 건드리지 않는다."""
    run = runner.run_script(_CLEANUP, extra_paths=[paths.script(HWP_COM).parent], timeout=60,
                            cwd=paths.kit_root())
    data = _json(run.stdout)
    if isinstance(data, dict) and data.get("registered_after") is False:
        return "해제함" if data.get("was_registered") else "없었음"
    return "해제 못 함"


def _index_file() -> Path:
    return paths.mcp_dir() / "verify_index.jsonl"


def _index_add(sha256: str, workdir: Path, pages: int) -> None:
    line = json.dumps({"sha256": sha256, "workdir": str(workdir), "pages": pages}, ensure_ascii=False)
    with open(_index_file(), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _index_pages(sha256: str) -> int | None:
    """그 내용(SHA-256)을 한글로 열어 확인한 마지막 기록의 쪽수. 없으면 None."""
    try:
        lines = _index_file().read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("sha256") == sha256 and isinstance(entry.get("pages"), int):
            return entry["pages"]
    return None


def _hangul_result(mode: str, run: runner.RunResult, data: dict, workdir: Path, cleanup: str | None) -> dict:
    status = "TIMEOUT" if run.timed_out else (data.get("status") or "RUNNER_ERROR")
    outs = data.get("outputs") if isinstance(data.get("outputs"), dict) else {}
    pages = data.get("pages")
    module_after = data.get("module_registered_after")
    preserved = data.get("existing_hwp_preserved")
    converted = outs.get("hwpx") if mode == "convert" else None
    made = (converted is not None and data.get("text_exact") is True) if mode == "convert" else bool(outs.get("pdf"))
    ok = run.ok and status == "COM_OK" and module_after is False and preserved is True and made
    if ok and mode == "verify":
        summary = f"한글로 열었어요: {pages}쪽 · 보안 모듈 해제 · 사용자 한글 그대로"
    elif ok:
        summary = f".hwpx로 바꿨어요: {pages}쪽 · 글 그대로 · 보안 모듈 해제 · 사용자 한글 그대로"
    elif run.timed_out:
        summary = f"한글 작업이 {HANGUL_TIMEOUT}초 안에 끝나지 않아 실패로 봐요"
    else:
        error = data.get("error") or next(iter(run.stderr.strip().splitlines()[-1:]), "")
        what = "확인" if mode == "verify" else "변환"
        summary = f"한글 {what}에 실패했어요({status})" + (f": {error}" if error else "")
    if cleanup == "해제함":
        summary += " · 남아 있던 보안 모듈을 해제했어요"
    elif cleanup == "해제 못 함":
        summary += " · 보안 모듈 값이 남았는지 확인하지 못했어요"
    extra = {"status": status, "pages": pages, "pdf": outs.get("pdf"), "text": outs.get("text"),
             "workdir": str(workdir), "module_registered_after": module_after, "existing_hwp_preserved": preserved}
    if mode == "convert":
        extra.update(converted=converted, text_exact=data.get("text_exact"))
    if data.get("error"):
        extra["error"] = data["error"]
    if cleanup is not None:
        extra["module_cleanup"] = cleanup
    outputs = [p for p in (outs.get("pdf"), outs.get("text"), converted) if p]
    result = from_run(replace(run, stdout="") if data else run, summary, outputs=outputs, **extra)
    result["ok"] = ok
    return result


def _hangul(mode: str, src: Path, *, update_preview: bool = True) -> dict:
    """hwp.py verify|convert를 한글 잠금 안에서 돌린다. 다른 한글 작업이 돌고 있으면 HangulBusy,
    Windows가 아니라 한글이 없으면 HangulUnavailable."""
    require_hangul()  # 훅(미리보기 "확인 중")을 부르기 전에 알린다
    paths.script(HWP)  # 스크립트가 없으면 훅을 부르기 전에 알린다
    job = paths.job_of(src)
    hooks = update_preview and mode == "verify" and job is not None
    started = False
    notes: list[str] = []
    result: dict = {"ok": False, "summary": "한글 확인을 마치지 못했어요"}  # 아래가 예외로 끊길 때 훅에 넘길 값
    try:
        with hangul_lock():
            workdir = _workdir(src, "vr" if mode == "verify" else "cv")
            workdir.parent.mkdir(parents=True, exist_ok=True)
            digest = _sha256(src)
            if hooks:
                started = True  # 시작 훅이 중간에 실패해도 끝 훅은 부른다
                notes.append(_call_hook(on_verify_start, job, src))
            # 작업 폴더는 hwp.py가 스스로 만든다(이미 있으면 거절한다). 맡기는 곳은 그 폴더 안뿐이다.
            run = run_kit(HWP, [mode, src, workdir], owned_dirs=[workdir], timeout=HANGUL_TIMEOUT)
            data = _json(runner.full_stdout(run))
            data = data if isinstance(data, dict) else {}
            cleanup = None
            if run.timed_out or data.get("module_registered_after") is True:
                cleanup = _cleanup_module()
            result = _hangul_result(mode, run, data, workdir, cleanup)
            if mode == "verify" and result["ok"]:
                try:  # 쪽수 기록은 덤이다. 기록을 못 해도 성공한 확인 결과는 그대로 돌려준다
                    _index_add(digest, workdir, result["pages"])
                except OSError as e:
                    notes.append(f"쪽수 기록(verify_index.jsonl)에 남기지 못했어요: {e}")
    finally:
        if started:  # 시작 훅을 불렀으면 성공·실패·예외 어느 경우에도 끝 훅을 부른다
            notes.append(_call_hook(on_verify_done, job, src, result))
    result.setdefault("warnings", []).extend(n for n in notes if n)
    return result


def _try_hangul(src: Path, *, update_preview: bool) -> tuple[dict | None, str | None]:
    try:
        return _hangul("verify", src, update_preview=update_preview), None
    except (HangulBusy, HangulUnavailable) as e:
        return None, str(e)


# ---- 쪽 그림 ----

def _png_dir(pdf: Path, out_dir: str | None) -> Path:
    """그림 폴더. 주지 않으면 PDF 옆에 새 폴더(png, png_02, png_03, …)."""
    if out_dir:
        target = resolve_path(out_dir)
    else:
        target, n = pdf.parent / "png", 1
        while target.exists():
            n += 1
            target = pdf.parent / f"png_{n:02d}"
    if guards.is_in_original(target):
        raise GuardError(f"원본 폴더에는 그림을 만들지 않아요: {target} out_dir로 다른 폴더를 주세요")
    if target.exists() and not target.is_dir():
        raise ValueError(f"그림 폴더 자리에 같은 이름의 파일이 있어요: {target}")
    return target


def _render(pdf: Path, out: Path, zoom: float, hwpx: Path | None) -> dict:
    if not 0 < zoom <= 4:
        raise ValueError("zoom은 0보다 크고 4 이하로 주세요")
    if out.is_dir() and any(_PNG_NAME.fullmatch(p.name) for p in out.iterdir()):
        return {"ok": False, "summary": f"out_dir로 준 폴더({out})는 이미 그림이 있는 폴더예요. "
                                        "다른 폴더를 주거나 비워 두세요. 비워 두면 PDF 옆에 새 폴더를 만들어요"}
    run = run_kit(RENDER, [pdf, out, zoom])
    # 쪽 목록은 PDF 쪽수와 실제로 생긴 p<k>.png로 정한다. 출력 줄(잘리지 않은 전체)에서는 쪽 번호별 값만 읽는다.
    ends = {}
    for line in runner.full_stdout(run).splitlines():
        m = _RENDER_LINE.match(line.strip())
        if m:
            ends[int(m.group(1))] = float(m.group(2))
    count = _page_count(pdf)
    made = sorted(int(p.stem[1:]) for p in out.iterdir() if _PNG_NAME.fullmatch(p.name)) if out.is_dir() else []
    pages = [{"page": k, "png": str(out / f"p{k}.png"), "content_end_pct": ends.get(k)} for k in made]
    extra: dict = {"pages": pages, "out_dir": str(out)}
    if not run.ok:
        ok, summary = False, _note_full(run, "쪽 그림을 만들지 못했어요", extra)
    elif not count:
        ok, summary = False, "PDF 쪽수를 읽지 못했어요"
    elif made != list(range(1, count + 1)):
        ok, summary = False, f"PDF는 {count}쪽인데 그림은 {len(made)}장만 생겼어요: {out}"
    else:
        ok, summary = True, f"쪽 그림 {count}장을 만들었어요: {out}"
    if ok and hwpx is not None:
        try:
            rooms = pagefit.room_by_page(pdf, hwpx)
        except Exception as e:  # noqa: BLE001  남은 공간은 덤이다. 재지 못해도 그림은 돌려준다
            summary += f". 남은 공간(room_mm)은 재지 못했어요: {e}"
        else:
            for p in pages:
                p["room_mm"] = rooms[p["page"] - 1]
    result = from_run(replace(run, stdout="") if ok else run, summary, outputs=[p["png"] for p in pages],
                      **extra)
    result["ok"] = ok
    return result


# ---- 글자 검사·글 대조·표 ----

def _check_pdf_args(words: list[str] | None, from_page: int) -> list[str]:
    words = [w for w in (words or []) if w]
    if any("," in w for w in words):
        raise ValueError("낱말에는 쉼표(,)를 넣을 수 없어요. 낱말을 나눠서 주세요")
    if from_page < 1:
        raise ValueError("from_page는 1 이상으로 주세요")
    return words


def _check_pdf(pdf: Path, words: list[str], from_page: int, src: Path | None, verbose: bool) -> dict:
    args = [pdf, "--from-page", from_page]
    if words:
        args += ["--words", ",".join(words)]
    if src is not None:
        args += ["--src", src]
    if verbose:
        args.append("-v")
    run = run_kit(CHECK_PDF, args)
    lines = [line.strip() for line in runner.full_stdout(run).splitlines() if line.strip()]
    last = lines[-1] if lines else ""
    passed = run.ok and last == "OK"
    found = re.fullmatch(r"CHECK (\d+) item\(s\)", last)
    if passed:
        summary = "글자 검사 OK"
    elif run.ok and found:
        summary = f"글자 검사에서 확인할 곳이 {found.group(1)}개 있어요"
    else:
        summary = "글자 검사를 마치지 못했어요"
    extra = {"result": last}
    result = from_run(run, _note_full(run, summary, extra), **extra)
    result["ok"] = passed
    return result


def _text_diff(before: Path, after: Path) -> dict:
    run = run_kit(TEXTDIFF, [before, after])
    full = runner.full_stdout(run).strip()
    same = run.ok and full == "글 차이 없음"
    if same:
        summary = "글 차이 없음"
    elif run.ok:
        changed = sum(1 for line in full.splitlines()
                      if line.startswith(("+", "-")) and not line.startswith(("+++", "---")))
        summary = f"글이 다른 곳이 있어요(바뀐 줄 {changed}개)"
    else:
        summary = "판 비교를 마치지 못했어요"
    extra = {"same": same, "diff": run.stdout.strip() if run.ok and not same else ""}  # 보여 주는 diff는 잘린 것
    summary = _note_full(run, summary, extra)
    return from_run(replace(run, stdout="") if run.ok else run, summary, **extra)


# ---- 도구 ----

@logged("hwpx_doctor")
def hwpx_doctor(file: Annotated[str, Field(description=".hwpx 파일 경로")]) -> dict:
    """HWPX 파일을 한글로 열기 전에 구조를 검사해요(한글이 못 열었던 실제 원인들). 파일을 만들거나 고친 뒤 가장 먼저 쓰고, "안 열려"·"손상됐대"라는 말을 들었을 때도 써요."""
    return _doctor(input_path(file))


@logged("hangul_verify")
def hangul_verify(
    file: Annotated[str, Field(description=".hwpx 파일 경로")],
    update_preview: Annotated[bool, Field(description="미리보기 그림과 상태를 유지하려면 false로 지정해요.")] = True,
) -> dict:
    """사용자 한글과 분리된 숨은 새 한글에서 HWPX 복사본을 열어 쪽수를 세고 PDF·글 파일을 만들어요(사용자가 연 한글은 건드리지 않아요). 끝났다고 말하기 전에 꼭 거치고, 1~5분 걸릴 수 있어요."""
    return _hangul("verify", input_path(file, (".hwpx",), HWPX_ONLY), update_preview=update_preview)


@logged("hangul_convert")
def hangul_convert(file: Annotated[str, Field(description=".hwp 파일 경로")]) -> dict:
    """사용자 한글과 분리된 숨은 새 한글에서 .hwp 복사본을 열어 .hwpx로 바꿔요(원본은 그대로, 사용자가 연 한글은 건드리지 않아요). .hwp 문서를 고치거나 검증하기 전에 먼저 써요."""
    return _hangul("convert", input_path(file, (".hwp",), "hangul_convert는 .hwp 파일만 받아요"))


@logged("render_pages")
def render_pages(
    pdf: Annotated[str, Field(description="PDF 경로(보통 hangul_verify가 만든 result.pdf)")],
    out_dir: Annotated[str | None, Field(description="그림을 만들 폴더. 비워 두면 PDF 옆에 새 폴더를 만들어요")] = None,
    zoom: Annotated[float, Field(description="확대 배율")] = 1.3,
    show: Annotated[list[int] | None, Field(description="결과에 그림을 바로 실을 쪽 번호(1부터, 최대 4쪽)")] = None,
    hwpx: Annotated[str | None, Field(description="그 PDF를 만든 .hwpx. 주면 쪽마다 남은 공간(room_mm)도 재요")] = None,
) -> list | dict:
    """PDF 쪽을 PNG 그림으로 만들고 쪽마다 내용이 끝나는 위치를 알려 줘요. 바뀐 쪽을 눈으로 볼 때 쓰고, show로 고른 쪽(최대 4쪽)은 그림을 결과에 바로 실어 줘요."""
    src = input_path(pdf)
    sheet = input_path(hwpx) if hwpx else None
    result = _render(src, _png_dir(src, out_dir), zoom, sheet)
    if not result["ok"]:
        return result  # 실패는 다른 도구의 오류처럼 dict 하나로 돌려준다
    if not show:
        return [result]
    by_page = {p["page"]: p for p in result["pages"]}
    chosen = list(dict.fromkeys(show))
    missing = [k for k in chosen if k not in by_page]
    chosen = [k for k in chosen if k in by_page]
    notes = []
    if missing:
        notes.append(f"없는 쪽은 뺐어요: {', '.join(map(str, missing))}(전체 {len(by_page)}쪽)")
    if len(chosen) > MAX_IMAGES:
        chosen = chosen[:MAX_IMAGES]
        notes.append(f"그림은 앞 {MAX_IMAGES}쪽({', '.join(map(str, chosen))}쪽)만 실었어요. "
                     "나머지는 pages의 png 경로로 열어 보세요")
    elif chosen:
        notes.append(f"{', '.join(map(str, chosen))}쪽 그림을 함께 실었어요")
    result["summary"] = ". ".join([result["summary"], *notes])
    return [result, *(Image(path=by_page[k]["png"]) for k in chosen)]


@logged("check_pdf")
def check_pdf(
    pdf: Annotated[str, Field(description="한글이 내보낸 PDF 경로")],
    words: Annotated[list[str] | None, Field(description="남으면 안 되는 낱말(예: 작년 학교 이름, 확인 필요)")] = None,
    from_page: Annotated[int, Field(description="짧은 줄을 이 쪽부터 찾아요")] = 2,
    src: Annotated[str | None, Field(description="그 PDF를 만든 .hwpx. 주면 낱말 중간 줄바꿈도 찾아요")] = None,
    verbose: Annotated[bool, Field(description="모든 줄을 위치와 함께 보여 줘요")] = False,
) -> dict:
    """한글이 내보낸 PDF에서 1~2글자만 남은 짧은 줄, 검은색이 아닌 글자, 남으면 안 되는 낱말, 낱말 중간 줄바꿈을 찾아요. 최종본을 넘기기 전에 쓰고, 마지막 줄이 OK여야 통과예요."""
    target = input_path(pdf)
    source = input_path(src) if src else None
    return _check_pdf(target, _check_pdf_args(words, from_page), from_page, source, verbose)


@logged("text_diff")
def text_diff(
    before: Annotated[str, Field(description="앞 판 .hwpx")],
    after: Annotated[str, Field(description="뒤 판 .hwpx")],
) -> dict:
    """두 HWPX의 글(표 칸 포함)을 문단 단위로 비교해요. 고치려던 곳만 바뀌었는지, 사용자가 직접 무엇을 고쳤는지 볼 때 써요."""
    return _text_diff(input_path(before), input_path(after))


@logged("dump_tables")
def dump_tables(
    file: Annotated[str, Field(description=".hwpx 파일 경로")],
    fill: Annotated[bool, Field(description="색칠한 칸의 색도 적어요")] = False,
) -> dict:
    """HWPX의 표를 줄·칸 글로 뽑아요(글 없이 색칠한 칸은 ■, 병합으로 가려진 자리는 〃). 한 문서 안 숫자·일정이 서로 맞는지 대조할 때 써요."""
    run = run_kit(DUMP_TABLES, [input_path(file), *(["--fill"] if fill else [])])
    count = sum(1 for line in runner.full_stdout(run).splitlines() if line.startswith("=== 표"))
    extra = {"tables": count}
    summary = _note_full(run, f"표 {count}개를 뽑았어요" if run.ok else "표를 뽑지 못했어요", extra)
    return from_run(run, summary, **extra)


def _verify_all_result(report: dict, done: list[str], problems: list[str], steps: list[dict],
                       started: float) -> dict:
    warnings = [w for s in steps for w in s.get("warnings", [])]
    outputs = [o for s in steps for o in s.get("outputs", [])]
    parts = list(done)
    if problems:
        parts.append("확인할 것: " + " / ".join(problems))
    if report["not_run"]:
        parts.append("미확인: " + ", ".join(STEP_NAMES[k] for k in report["not_run"]))
    if isinstance(report["pngs"], list):
        parts.append(TODO)
    summary = ". ".join(parts)
    return {"ok": not problems, "summary": ("⚠ " + summary) if warnings else summary, "warnings": warnings,
            "outputs": outputs, "report": report, "seconds": round(time.monotonic() - started, 2)}


@logged("verify_all")
def verify_all(
    file: Annotated[str, Field(description="검증할 .hwpx")],
    compare_to: Annotated[str | None, Field(description="쪽수와 글을 비교할 원본이나 직전 판 .hwpx")] = None,
    words: Annotated[list[str] | None, Field(description="남으면 안 되는 낱말(예: 작년 학교 이름, 확인 필요)")] = None,
    from_page: Annotated[int, Field(description="짧은 줄을 이 쪽부터 찾아요")] = 2,
    update_preview: Annotated[bool, Field(description="비교할 판과 이번 판 모두 미리보기 그림과 상태를 유지하려면 false로 지정해요.")] = True,
) -> dict:
    """검증 순서(정적 검사 → 숨은 한글로 열기 → 쪽수 비교 → 쪽 그림 → 글자 검사 → 글 대조)를 한 번에 돌려 보고 모양으로 돌려줘요. 끝났다고 말하기 전에 쓰고, 돌리지 않은 검사는 "미확인"으로 적히며 바뀐 쪽 그림은 직접 열어 봐야 해요."""
    started = time.monotonic()
    src = input_path(file, (".hwpx",), HWPX_ONLY)
    before = (input_path(compare_to, (".hwpx",), "compare_to가 .hwp면 먼저 hangul_convert로 .hwpx 복사본을 만들어 주세요")
              if compare_to else None)
    words = _check_pdf_args(words, from_page)
    report = {"file": str(src), "sha12": sha12(src), "doctor": UNCHECKED, "hangul": UNCHECKED,
              "pngs": UNCHECKED, "room_mm": UNCHECKED, "check_pdf": UNCHECKED, "text_diff": UNCHECKED,
              "not_run": [], "todo": TODO}
    done: list[str] = []
    problems: list[str] = []
    steps: list[dict] = []

    # 1. 정적 검사. ERROR면 한글로 열지 않고 멈춘다
    doctor = _doctor(src)
    steps.append(doctor)
    report["doctor"] = {"ok": doctor["ok"], "errors": doctor.get("errors"), "findings": doctor.get("findings")}
    if not doctor["ok"]:
        problems.append(doctor["summary"])
        report["not_run"] = ["hangul", "render", "check_pdf", "text_diff"]
        return _verify_all_result(report, done, problems, steps, started)
    done.append(doctor["summary"])

    # 3. 쪽수 비교 대상. 기록에 없으면 그것도 한글로 연다(미리보기가 이번 판으로 끝나도록 먼저 연다)
    pages_before: int | str = UNCHECKED
    skip_hangul = None  # 이번 판을 한글로 열지 않는 이유
    if before is not None:
        known = _index_pages(_sha256(before))
        if known is not None:
            pages_before = known
        else:
            prev, busy = _try_hangul(before, update_preview=update_preview)
            if prev is not None:
                steps.append(prev)
            if prev is not None and prev["ok"]:
                pages_before = prev["pages"]
            elif prev is not None and prev.get("status") == "TIMEOUT":
                # 한 번 더 열면 두 번의 제한 시간이 도구 제한(600초)을 넘는다
                skip_hangul = (f"비교할 판을 한글로 여는 데 {HANGUL_TIMEOUT}초가 넘게 걸려 멈췄어요. 도구 제한 시간을 "
                               "넘지 않게 이번 판은 한글로 열지 않았어요. 이번 판은 hangul_verify로 따로 확인해 주세요")
            else:
                problems.append("비교할 판을 한글로 열지 못해 쪽수 비교는 미확인이에요: "
                                + (busy or prev["summary"]))

    # 2. 한글로 열기
    current, busy = (None, skip_hangul) if skip_hangul else _try_hangul(src, update_preview=update_preview)
    if current is None:
        problems.append(busy)
        report["not_run"] += ["hangul", "render", "check_pdf"]
    else:
        steps.append(current)
        report["hangul"] = {"status": current["status"], "pages_before": pages_before,
                            "pages_after": current["pages"],
                            "module_registered_after": current["module_registered_after"],
                            "existing_hwp_preserved": current["existing_hwp_preserved"]}
        if not current["ok"]:
            problems.append(current["summary"])
            report["not_run"] += ["render", "check_pdf"]
        else:
            pages_after = current["pages"]
            if isinstance(pages_before, int):
                done.append(f"한글 COM_OK {pages_before}쪽 → {pages_after}쪽")
                if pages_before != pages_after:
                    problems.append(f"쪽수가 바뀌었어요: {pages_before}쪽 → {pages_after}쪽")
            else:
                done.append(f"한글 COM_OK {pages_after}쪽(비교할 판 쪽수는 미확인)")
            done.append("보안 모듈 해제 · 사용자 한글 그대로")
            pdf = Path(current["pdf"])

            # 4. 그림으로 보기(그림은 에이전트가 직접 연다)
            shot = _render(pdf, Path(current["workdir"]) / "png", 1.3, src)
            steps.append(shot)
            if shot["ok"]:
                report["pngs"] = [p["png"] for p in shot["pages"]]
                rooms = [p.get("room_mm") for p in shot["pages"]]
                if all(r is not None for r in rooms):
                    report["room_mm"] = rooms
                done.append(f"쪽 그림 {len(rooms)}장" + ("" if isinstance(report["room_mm"], list)
                                                       else "(남은 공간은 재지 못했어요)"))
            else:
                problems.append(shot["summary"])
                report["not_run"].append("render")

            # 5. 글자 검사
            check = _check_pdf(pdf, words, from_page, src, False)
            steps.append(check)
            report["check_pdf"] = {"ok": check["ok"], "result": check.get("result"), "output": check["stdout"]}
            if "full_output" in check:
                report["check_pdf"]["full_output"] = check["full_output"]
            (done if check["ok"] else problems).append(check["summary"])

    # 6. 안 바뀐 곳 대조
    if before is None:
        report["not_run"].append("text_diff")
    else:
        diff = _text_diff(before, src)
        steps.append(diff)
        report["text_diff"] = {"ok": diff["ok"], "same": diff["same"], "diff": diff["diff"]}
        if "full_output" in diff:
            report["text_diff"]["full_output"] = diff["full_output"]
        (done if diff["ok"] else problems).append(diff["summary"])
    return _verify_all_result(report, done, problems, steps, started)


def register(mcp: FastMCP) -> None:
    """검증 도구를 단다(묶음 core). 도구 설명은 함수 설명글이다."""
    for fn in (hwpx_doctor, hangul_verify, hangul_convert, check_pdf, text_diff, dump_tables, verify_all):
        mcp.add_tool(fn, description=inspect.cleandoc(fn.__doc__))
    # 그림(Image)을 결과 뒤에 실으므로 구조화 출력 없이 단다
    mcp.add_tool(render_pages, description=inspect.cleandoc(render_pages.__doc__), structured_output=False)
