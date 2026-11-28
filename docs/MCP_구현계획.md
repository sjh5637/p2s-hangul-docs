# 한글 문서작업 키트 MCP — 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 키트의 스킬·스크립트·규칙을 이 폴더에서만 붙는 MCP 서버(`p2s_mcp`)로 묶고, 미리보기 창(지금 하는 일, 골라 전하기, 요소 목록)과 보완 기록을 더한다.

**Architecture:** `mcp/` 아래 파이썬 패키지 하나. 모든 키트 스크립트는 공통 실행 통로(`runner.py`)가 `.venv` 파이썬 하위 프로세스로 돌리고, 그 통로가 쓰기 감시(audit hook)와 실행 전후 대조로 원본을 지킨다. 스킬·규칙 문서는 복사하지 않고 제자리에서 읽어 내준다. 미리보기는 `.runtime/미리보기/<작업>/`의 정적 HTML이 `state.js`를 2초마다 다시 읽는 방식이다.

**Tech Stack:** Python 3.11(`.venv`), `mcp` 파이썬 SDK(FastMCP, stdio), lxml, pymupdf, Pillow, pywin32, pytest, 바닐라 JS(빌드 없음), PowerShell(`setup.ps1`).

**Spec:** `docs/MCP_설계.md` (실행자는 이 계획과 설계를 함께 읽는다)

**참고 코드(버릴 시험판, Git 밖):** `.runtime/mcp/spike/` — `preview_select_demo.py`(미리보기·고르기·요소 목록 화면과 PDF 위치 뽑기), `edit_grade.py`·`edit_fill.py`(시험 편집), `measure.py`·`measure2.py`(쪽 설정·줄 높이 재기). 화면 동작은 이 시험판을 사용자가 보고 승인했다.

## Global Constraints

- Windows 전용. 서버는 `.venv/Scripts/python.exe -X utf8 -m p2s_mcp`로 돈다. 서버 프로세스는 stdout에 MCP 통신 말고는 아무것도 쓰지 않는다.
- 키트 스크립트는 import하지 않고 하위 프로세스로 부른다. 부를 때마다 원래 자리의 파일을 실행한다(스크립트를 고치면 다음 호출부터 반영).
- 스킬 내용·`AGENTS.md`는 복사하지 않는다. 외부 `hwpx` 스킬(`.claude/skills/hwpx/`, 라이선스 표기 없음)은 저장소에 넣지 않고 설치된 자리에서 부른다.
- 쓰기 규칙: `작업/*/원본/` 아래에는 쓰지 않는다. 이미 있는 파일은 덮어쓰지 않는다(옵션 없음). 예외는 MCP가 만든 자기 폴더(`.runtime/미리보기/`, `.runtime/mcp/`, 한글 확인 작업 폴더)뿐이다.
- 한글 COM은 `hwp_com.py`(=`hwp.py`)로만 다룬다. `finalize_hwpx.py --hancom`·`--visible`은 막는다. 한글 작업은 한 번에 하나(잠금), 잠겨 있으면 기다리지 않고 "다른 한글 작업 중"을 돌려준다.
- 이 폴더에서 켤 때만 붙는다(Claude Code는 프로젝트 범위 등록, 전역 등록 금지).
- 시간 초과·무응답은 실패로 돌려준다.
- 결과 문구·도구 설명은 쉬운 한국어. 파일을 만든 도구는 경로와 SHA256 앞 12자리를 돌려준다.
- 사용 기록과 보완 목록에는 문서 내용·파일 이름·사람·학교 이름을 남기지 않는다(작업 번호만).
- 커밋은 `mcp` 가지에서만 한다. `작업/`, `.runtime/`은 커밋하지 않는다. `main` 합치기와 푸시는 마지막 작업에서 사용자 확인 뒤에 한다. 커밋 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- 시험 명령: `.venv/Scripts/python.exe -X utf8 -m pytest mcp/tests -q`. 한글이 필요한 시험은 `@pytest.mark.hangul`(환경 변수 `P2S_TEST_HANGUL=1`일 때만), 브라우저 시험은 `@pytest.mark.browser`(`P2S_TEST_BROWSER=1`).

## Review Focus

1. **한글·공백·가운뎃점(·)·괄호가 든 경로, Z: 드라이브 경로** — 모든 도구가 그대로 받아 처리해야 한다. Task 3에서 `원본`·`·`·공백이 든 임시 경로로 감시·대조 시험, Task 7에서 `·`가 든 이름의 열기 시험.
2. **스크립트가 cp949 바이트나 아주 긴 출력을 낼 때** — 서버가 죽거나 통신이 깨지면 안 된다. Task 3에서 cp949 바이트와 10만 자 출력 스크립트 시험(잘라서 돌려줌, `ok` 판정 유지).
3. **한글 확인이 오래 걸리거나 멈출 때** — 잠금이 풀리고, 결과는 실패이며, 숨은 한글 정리는 `hwp_com.py`가 한다. Task 3에서 시간 초과 시험, Task 4에서 예외가 나도 잠금이 풀리는 시험.
4. **Claude Code와 Codex가 동시에 서버를 띄웠을 때** — 한글 작업이 겹치지 않아야 한다. Task 4에서 다른 프로세스가 잠금을 쥔 상태 시험.
5. **30~40쪽 문서** — 쪽 그림·요소 목록이 느려지거나 도구 결과가 너무 커지면 안 된다. Task 5에서 40쪽 PDF로 `render_pages`가 그림을 요청한 쪽만(최대 4쪽) 싣는 시험, Task 8에서 40쪽 PDF `publish` 시간 시험(60초 안).

---

### Task 0: 시험 — 뼈대 서버로 연결 확인 (설계 "단계 0")

목적: 나머지를 짜기 전에 네 가지를 실제로 확인해 설계에 적는다. 이 작업의 코드는 Task 1~5에서 그대로 자란다.

**Files:**
- Create: `mcp/pyproject.toml`, `mcp/p2s_mcp/__init__.py`, `mcp/p2s_mcp/__main__.py`, `mcp/p2s_mcp/server.py`
- Create: `.mcp.json`
- Modify: `.claude/settings.json`(env), `requirements.txt`, `.gitignore`(필요 시)
- Modify: `docs/MCP_설계.md`(결과 기록)

**Interfaces:**
- Produces: `p2s_mcp.server.build_server() -> FastMCP`, `p2s_mcp.__main__`이 `build_server().run()`(stdio).

- [ ] **Step 1: 가지 만들기** — `git switch -c mcp` (저장소 상태가 깨끗한지 먼저 `git status`).
- [ ] **Step 2: 패키지 설치** — `uv pip install --python .venv/Scripts/python.exe mcp pytest`. 설치된 판을 `requirements.txt`에 `mcp==<판>`·`pytest==<판>`으로 적는다.
- [ ] **Step 3: `mcp/pyproject.toml`** — 이름 `p2s-hangul-mcp`, 판 `0.1.0`, 패키지 `p2s_mcp`, `[tool.pytest.ini_options] testpaths=["tests"]`, markers `hangul`·`browser`. 그다음 `uv pip install --python .venv/Scripts/python.exe -e mcp`.
- [ ] **Step 4: 뼈대 서버** — `build_server()`는 FastMCP(이름 `p2s-hangul`)에 시험 도구 둘을 단다: `hwpx_doctor(file)`(= `hwpx_doctor.py <file> --json` 하위 프로세스 결과 그대로)와 `hangul_verify(file)`(= `hwp.py verify <file> <.runtime/hwp/mcp_spike/<새 폴더>>` 결과 JSON). 아직 보호 장치 없음.
- [ ] **Step 5: Claude Code 등록** — 저장소 맨 위 `.mcp.json`:
  ```json
  {"mcpServers": {"p2s-hangul": {"command": ".venv/Scripts/python.exe", "args": ["-X", "utf8", "-m", "p2s_mcp"]}}}
  ```
  `.claude/settings.json`에 `"env": {"MCP_TOOL_TIMEOUT": "600000"}`를 더한다(기존 `enabledPlugins` 유지).
- [ ] **Step 6: Claude Code에서 확인** — 새 Claude Code를 이 폴더에서 켠다. `/mcp`에 `p2s-hangul`이 보이는지, `hwpx_doctor`를 `.runtime/hwp/mcp_test/v14.hwpx`로 불러 `OK`가 오는지, `hangul_verify`가 COM_OK·2쪽을 돌려주는지(5분 안) 본다. 상대 경로 `command`가 안 되면 `setup.ps1`이 `claude mcp add --scope local`로 절대 경로를 넣는 방식으로 바꾼다(전역 `--scope user` 금지).
- [ ] **Step 7: Codex에서 확인** — 사용자에게 넣을 내용을 보여 주고 승인을 받은 뒤, Codex 설정에 서버를 넣는다(먼저 이 폴더 범위 설정이 되는지 Codex 문서·`codex --help`로 확인하고, 되면 그쪽). `tool_timeout_sec = 600`. Codex를 이 폴더에서 켜서 두 도구를 부른다. 확인: ① COM_OK가 나오는지(샌드박스 밖에서 도는지) ② 시간제한 ③ 한글 경로·출력 ④ 이 폴더 밖에서 켰을 때 붙는지.
- [ ] **Step 8: 다른 폴더 확인** — 이 폴더 밖(예: 빈 임시 폴더)에서 Claude Code를 켜 `p2s-hangul`이 없는지 본다.
- [ ] **Step 9: 기록** — `docs/MCP_설계.md` "단계 0" 아래에 결과를 적는다: Claude 등록 방식, Codex 등록 방식(폴더 범위 가능 여부 → 안 되면 Task 11의 "키트 밖 조용히" 필수), 두 쪽 시간제한 값, COM 결과, 긴 작업을 "시작→상태 확인"으로 나눌 필요가 있는지. **나눌 필요가 있으면 여기서 멈추고 사용자와 Task 5 설계를 다시 정한다.**
- [ ] **Step 10: 커밋** — `git add mcp .mcp.json .claude/settings.json requirements.txt docs/MCP_설계.md docs/MCP_구현계획.md` → `git commit -m "feat(mcp): skeleton server and connection check"`.

---

### Task 1: 경로와 시험 바탕

**Files:**
- Create: `mcp/p2s_mcp/paths.py`
- Create: `mcp/tests/conftest.py`, `mcp/tests/test_paths.py`

**Interfaces:**
- Produces (`paths.py`):
  - `kit_root() -> Path` — 환경 변수 `P2S_KIT_ROOT`가 있으면 그것, 없으면 이 파일 위치에서 `mcp/`의 부모.
  - `skills_dir() -> Path` = `kit_root()/.claude/skills`
  - `jobs_dir() -> Path` — `P2S_JOBS_DIR` 또는 `kit_root()/작업`
  - `runtime_dir() -> Path` — `P2S_RUNTIME_DIR` 또는 `kit_root()/.runtime`
  - `mcp_dir() -> Path` = `runtime_dir()/mcp` (없으면 만든다)
  - `docs_dir() -> Path` — `P2S_DOCS_DIR` 또는 `kit_root()/docs`
  - `script(rel: str) -> Path` — `skills_dir()/rel`. 없으면 `FileNotFoundError("…스크립트가 없어요. setup.ps1을 실행했는지 확인해 주세요")`.
  - `job_of(path: Path) -> str | None` — 경로가 `jobs_dir()/<작업>/…` 안이면 `<작업>` 폴더 이름.
- Produces (`conftest.py` 시험 바탕):
  - `kit_tmp` — `P2S_JOBS_DIR`·`P2S_RUNTIME_DIR`·`P2S_DOCS_DIR`을 `tmp_path` 아래로 돌리고 `작업/01_시험 작업·가/{원본,결과,참고}`를 만든 뒤 `.jobs`, `.job`(그 작업 폴더), `.runtime`, `.docs`를 담은 객체를 준다.
  - `tmp_kit_docs` — `kit_tmp`를 쓰고, `docs/MCP_보완목록.md`를 머리글만 있는 상태로 만들어 그 경로를 준다.
  - `sample_hwpx` — `hwpx/scripts/create_document.py`로 문단 2개 + 3×3 표 하나인 Markdown을 `.hwpx`로 만든다(세션당 한 번).
  - `sample_pdf` — pymupdf로 만든 A4 2쪽 PDF(1쪽 글 두 줄, 2쪽 3×3 표 선과 글).
  - `long_pdf` — 40쪽 PDF.
  - `hangul` 표시가 붙은 시험은 `P2S_TEST_HANGUL=1`이 아니면 건너뛴다(`browser`도 같은 방식).
  - 시험 도우미(`conftest.py`에 함수로): `write_script(dir, code) -> Path`(utf-8 `.py` 쓰기), `make_duplicate_entry_copy(hwpx, dir) -> Path`(zip에 같은 이름 항목을 한 번 더 넣은 사본), `edited_copy_of(pdf, page, tmp) -> Path`(그 쪽에 글 한 줄을 더한 사본), `tool_names(server) -> set[str]`(`asyncio.run(server.list_tools())`의 이름), `edge_dump_dom(html) -> str`(시험판 때처럼 `msedge --headless=new --dump-dom`, 별도 `--user-data-dir`), 상수 `FIRST_WORD`(`sample_hwpx` 첫 문단 첫 낱말).

- [ ] **Step 1: 실패하는 시험**

```python
def test_job_of_detects_job(kit_tmp):
    f = kit_tmp.job / "결과" / "20261128_계획서_v1.hwpx"
    assert paths.job_of(f) == "01_시험 작업·가"

def test_job_of_outside(tmp_path):
    assert paths.job_of(tmp_path / "x.hwpx") is None

def test_script_missing_message():
    with pytest.raises(FileNotFoundError, match="setup.ps1"):
        paths.script("없는/스크립트.py")

def test_sample_hwpx_has_table(sample_hwpx):
    import zipfile
    assert b"<hp:tbl" in zipfile.ZipFile(sample_hwpx).read("Contents/section0.xml")
```

- [ ] **Step 2: 실패 확인** — `pytest mcp/tests/test_paths.py -q` → FAIL(모듈 없음).
- [ ] **Step 3: `paths.py`와 `conftest.py` 구현**
- [ ] **Step 4: 통과 확인** — 같은 명령 → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): paths and test fixtures`.

---

### Task 2: 쓰기 규칙 검사와 실행 전후 대조

**Files:**
- Create: `mcp/p2s_mcp/guards.py`, `mcp/tests/test_guards.py`

**Interfaces:**
- Consumes: `paths.jobs_dir()`
- Produces:
  - `class GuardError(Exception)` — 메시지는 사용자에게 그대로 보여 줄 한국어.
  - `original_dirs() -> list[Path]` — `jobs_dir()/*/원본`.
  - `is_in_original(path: Path) -> bool` — 대소문자·`..`·슬래시 방향과 무관하게(`os.path.normcase` + `resolve`).
  - `check_output(path: str | Path) -> Path` — 원본 안이면 `GuardError("원본 폴더에는 쓰지 않아요: …")`, 이미 있으면 `GuardError("이미 있는 파일은 덮어쓰지 않아요: … 새 이름은 next_version_path 도구로 받으세요")`. 통과하면 절대 경로.
  - `@dataclass Change: path: Path; kind: Literal["changed", "removed"]; in_original: bool`
  - `class Snapshot` — `Snapshot.take(extra: Iterable[Path] = ()) -> Snapshot`(`jobs_dir()` 아래 모든 파일 + extra 파일의 크기·수정시각), `diff(after: Snapshot) -> list[Change]`(크기·수정시각이 다른 파일만 SHA256으로 다시 비교해 진짜 바뀐 것만).

- [ ] **Step 1: 실패하는 시험**

```python
def test_refuse_original(kit_tmp):
    with pytest.raises(GuardError, match="원본"):
        check_output(kit_tmp.job / "원본" / "새.hwpx")

def test_refuse_original_case_and_dots(kit_tmp):
    p = str(kit_tmp.job / "결과" / ".." / "원본" / "x.hwpx").upper()
    with pytest.raises(GuardError):
        check_output(p)

def test_refuse_existing(kit_tmp):
    f = kit_tmp.job / "결과" / "a.hwpx"; f.write_bytes(b"x")
    with pytest.raises(GuardError, match="덮어쓰지"):
        check_output(f)

def test_allow_new_outside_jobs(tmp_path):
    assert check_output(tmp_path / "제출 폴더" / "새·파일.hwpx").name == "새·파일.hwpx"

def test_snapshot_detects_original_change(kit_tmp):
    f = kit_tmp.job / "원본" / "양식.hwpx"; f.write_bytes(b"a")
    before = Snapshot.take()
    f.write_bytes(b"b")
    [c] = before.diff(Snapshot.take())
    assert c.kind == "changed" and c.in_original

def test_snapshot_ignores_touch_without_content_change(kit_tmp):
    f = kit_tmp.job / "결과" / "a.txt"; f.write_bytes(b"a")
    before = Snapshot.take()
    os.utime(f, None)
    assert before.diff(Snapshot.take()) == []
```

- [ ] **Step 2: 실패 확인** — `pytest mcp/tests/test_guards.py -q` → FAIL.
- [ ] **Step 3: `guards.py` 구현**
- [ ] **Step 4: 통과 확인** → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): output guard and before/after snapshot`.

---

### Task 3: 공통 실행 통로와 쓰기 감시

**Files:**
- Create: `mcp/p2s_mcp/runner.py`, `mcp/p2s_mcp/_guarded_run.py`, `mcp/tests/test_runner.py`

**Interfaces:**
- Consumes: `guards.original_dirs()`, `guards.Snapshot`, `paths.mcp_dir()`
- Produces:
  - `@dataclass RunResult: ok: bool; code: int | None; stdout: str; stderr: str; seconds: float; timed_out: bool; violations: list[str]`
  - `run_script(script: Path, args: Sequence[str] = (), *, outputs: Sequence[Path] = (), owned_dirs: Sequence[Path] = (), timeout: int = 300, extra_paths: Sequence[Path] = (), cwd: Path | None = None, stdin: str | None = None) -> RunResult`
    - 명령: `[sys.executable, "-X", "utf8", <_guarded_run.py>, <policy.json>, <script>, *args]`. 정책 파일은 `mcp_dir()/policy/<uuid>.json`(끝나면 지운다): `forbidden_dirs`=원본 폴더들, `outputs`=허용 출력, `owned_dirs`=owned_dirs + `mcp_dir()` + `tempfile.gettempdir()`.
    - 환경: `PYTHONPATH` = extra_paths + 스크립트 폴더, `PYTHONIOENCODING=utf-8`. 창을 띄우지 않는다(`CREATE_NO_WINDOW`).
    - 출력은 utf-8(`errors="replace"`)로 풀고, 각각 2만 자가 넘으면 앞 1만·뒤 1만만 남기고 가운데에 `…(N자 줄임)…`.
    - 실행 전후 `Snapshot` 대조(`extra`=args 중 존재하는 파일). 바뀐 파일마다 `violations`에 "원본 파일이 바뀌었어요: …" 또는 "기존 파일이 바뀌었어요: …". stderr에 `P2S-GUARD`가 있으면 그 줄도 `violations`에.
    - `ok = code == 0 and not timed_out and not violations`.
    - 시간 초과: 프로세스 트리 종료(`taskkill /T /F /PID`), `timed_out=True`. 한글 COM 서버는 이 트리에 없으므로 한글 도구는 `hwp_com` 자체 시간제한(300초)보다 긴 420초로 부른다(Task 5).
- `_guarded_run.py` (MCP 서버가 아니라 하위 프로세스 안에서 돈다): 정책을 읽고 `sys.addaudithook`을 건 뒤 `runpy.run_path(script, run_name="__main__")`(`sys.argv`를 스크립트 기준으로 바꿔서). 감시 규칙:

```python
# open 이벤트: args = (path, mode, flags). mode 가 str 이면 'w','a','x','+' 포함 여부,
# None 이면 flags & (O_WRONLY|O_RDWR|O_CREAT|O_TRUNC|O_APPEND) 로 쓰기 판정.
# os.remove / os.rename / os.replace / os.rmdir / shutil.rmtree / os.truncate 도 같은 판정(대상 경로).
def judge(p):                       # p = normcase(abspath(path))
    if under(p, forbidden_dirs):    raise PermissionError(f"P2S-GUARD 원본 폴더 쓰기 거절: {path}")
    if exists(p) and p not in outputs and p not in created and not under(p, owned_dirs):
        raise PermissionError(f"P2S-GUARD 이미 있는 파일 덮어쓰기 거절: {path}")
    if not exists(p): created.add(p)
```

- [ ] **Step 1: 실패하는 시험** — 시험마다 `tmp_path`에 작은 스크립트를 써서 돌린다.

```python
def test_new_output_ok(kit_tmp, tmp_path):
    out = kit_tmp.job / "결과" / "새 파일·1.txt"
    s = write_script(tmp_path, f"open(r'{out}','w',encoding='utf-8').write('가')")
    r = run_script(s, outputs=[out])
    assert r.ok and out.read_text(encoding="utf-8") == "가"

def test_block_original_write(kit_tmp, tmp_path):
    s = write_script(tmp_path, f"open(r'{kit_tmp.job / '원본' / 'x.txt'}','w').write('x')")
    r = run_script(s)
    assert not r.ok and any("원본" in v for v in r.violations)
    assert not (kit_tmp.job / "원본" / "x.txt").exists()

def test_block_overwrite_existing(kit_tmp, tmp_path):
    f = kit_tmp.job / "결과" / "a.txt"; f.write_text("old")
    r = run_script(write_script(tmp_path, f"open(r'{f}','w').write('new')"))
    assert not r.ok and f.read_text() == "old"

def test_rewrite_own_new_file_ok(kit_tmp, tmp_path):
    out = kit_tmp.job / "결과" / "b.txt"
    s = write_script(tmp_path, f"p=r'{out}'\nopen(p,'w').write('1')\nopen(p,'a').write('2')")
    assert run_script(s, outputs=[out]).ok

def test_child_process_change_caught_by_snapshot(kit_tmp, tmp_path):
    f = kit_tmp.job / "원본" / "양식.txt"; f.write_text("a")
    code = f"import subprocess,sys\nsubprocess.run([sys.executable,'-c',\"open(r'{f}','w').write('b')\"])"
    r = run_script(write_script(tmp_path, code))
    assert not r.ok and any("원본 파일이 바뀌었어요" in v for v in r.violations)

def test_timeout(tmp_path):
    r = run_script(write_script(tmp_path, "import time; time.sleep(30)"), timeout=2)
    assert r.timed_out and not r.ok

def test_cp949_and_long_output(tmp_path):
    code = "import sys; sys.stdout.buffer.write('한글'.encode('cp949')); print('x'*100000)"
    r = run_script(write_script(tmp_path, code))
    assert r.ok and len(r.stdout) < 25000 and "줄임" in r.stdout

def test_script_edit_applies_next_call(tmp_path):      # 스크립트를 고치면 다음 호출부터 반영
    s = write_script(tmp_path, "print('처음')")
    assert run_script(s).stdout.strip() == "처음"
    s.write_text("print('고침')", encoding="utf-8")
    assert run_script(s).stdout.strip() == "고침"
```

- [ ] **Step 2: 실패 확인** — `pytest mcp/tests/test_runner.py -q` → FAIL.
- [ ] **Step 3: `runner.py`·`_guarded_run.py` 구현**
- [ ] **Step 4: 통과 확인** → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): guarded script runner`.

---

### Task 4: 한글 잠금, 사용 기록, 결과 모양

**Files:**
- Create: `mcp/p2s_mcp/com_lock.py`, `mcp/p2s_mcp/usage_log.py`, `mcp/p2s_mcp/results.py`
- Create: `mcp/tests/test_lock_log_results.py`

**Interfaces:**
- Produces:
  - `class HangulBusy(Exception)`; `hangul_lock() -> ContextManager[None]` — `mcp_dir()/hangul.lock`을 `msvcrt.locking(fd, LK_NBLCK, 1)`로 잡는다. 못 잡으면 `HangulBusy("다른 한글 작업이 돌고 있어요. 끝난 뒤 다시 불러 주세요")`. 예외가 나도 풀린다. 프로세스가 죽으면 운영체제가 푼다.
  - `log_call(tool: str, ok: bool, seconds: float, error_kind: str | None, job: str | None) -> None` — `mcp_dir()/usage.jsonl`에 `{"ts","tool","ok","sec","err","job"}` 한 줄. `job`은 앞의 번호(`"04"`)만.
  - `sha12(path: Path) -> str`
  - `from_run(run: RunResult, summary: str, outputs: Sequence[Path] = (), **extra) -> dict` → `{"ok", "summary", "warnings": run.violations, "outputs": [{"path","sha12"}...], "stdout", "stderr"(실패일 때만), "seconds", **extra}`. `warnings`가 있으면 `summary` 앞에 `"⚠ "`.
  - `logged(tool: str) -> Callable` — 도구 함수 감싸개. 걸린 시간을 재 `log_call`. `GuardError`·`HangulBusy`·`FileNotFoundError`·`ValueError`는 `{"ok": False, "summary": str(e)}`로 돌려준다(그 밖의 예외는 그대로 올린다). 작업 번호는 인자 중 첫 경로에서 `paths.job_of`로 찾는다.

- [ ] **Step 1: 실패하는 시험**

```python
def test_lock_busy_from_other_process(kit_tmp):
    holder = subprocess.Popen([sys.executable, "-c", HOLD_LOCK_SRC])   # 잠금 잡고 5초 대기
    wait_until_locked()
    with pytest.raises(HangulBusy):
        with hangul_lock(): pass
    holder.kill()

def test_lock_released_after_exception(kit_tmp):
    with pytest.raises(ValueError):
        with hangul_lock(): raise ValueError
    with hangul_lock(): pass

def test_usage_log_has_no_file_names(kit_tmp):
    log_call("hwpx_doctor", True, 0.5, None, "04_예시 평가 2학기 정리")
    line = json.loads((paths.mcp_dir() / "usage.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["job"] == "04" and "예시 평가" not in json.dumps(line, ensure_ascii=False)

def test_logged_turns_guard_error_into_result(kit_tmp):
    @logged("t")
    def f(file): raise GuardError("원본 폴더에는 쓰지 않아요")
    assert f(str(kit_tmp.job / "원본" / "a")) == {"ok": False, "summary": "원본 폴더에는 쓰지 않아요"}
```

- [ ] **Step 2: 실패 확인** → FAIL.
- [ ] **Step 3: 세 모듈 구현**
- [ ] **Step 4: 통과 확인** → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): hangul lock, usage log, result shape`.

---

### Task 5: 검증 도구 (`p2s-hwpx-verify`)

**Files:**
- Create: `mcp/p2s_mcp/pagefit.py`, `mcp/p2s_mcp/tools_verify.py`
- Modify: `mcp/p2s_mcp/server.py`(Task 0 시험 도구를 이 모듈로 바꿈)
- Create: `mcp/tests/test_pagefit.py`, `mcp/tests/test_tools_verify.py`

**Interfaces:**
- Consumes: `runner.run_script`, `com_lock.hangul_lock`, `results.from_run`/`logged`, `guards.check_output`, `paths.*`
- Produces (`pagefit.py`):
  - `body_bottom_mm(hwpx: Path) -> float` — 첫 `hp:pagePr`의 `height − margin.bottom − margin.footer`(HWPUNIT, 1mm = 283.465).
  - `content_bottom_mm(page: pymupdf.Page, limit_mm: float) -> float` — 글 블록·표·그림 아래 끝 중 `limit_mm + 2` 이하인 것의 최댓값(쪽 테두리 같은 바깥 선 제외).
  - `room_by_page(pdf: Path, hwpx: Path) -> list[float]` — 쪽마다 `body_bottom − content_bottom`(mm, 소수 1자리).
- Produces (`tools_verify.py`, 모두 `@logged`, `register(mcp)`로 등록, 묶음 `core`):
  - `hwpx_doctor(file: str) -> dict` — `--json` 결과를 `findings`로. `ok` = 종료 코드 0.
  - `hangul_verify(file: str) -> dict` — 작업 폴더 `runtime_dir()/hwp/<job 또는 "misc">/<파일 stem 앞 40자>_vr<NN>`(없는 NN). `hangul_lock` 안에서 `hwp.py verify`를 `timeout=420`으로. 결과: `pages, pdf, text, workdir, module_registered_after, existing_hwp_preserved`. `mcp_dir()/verify_index.jsonl`에 `{sha256, workdir, pages}`. 작업 파일이면 미리보기 훅(Task 8에서 연결; 여기서는 `on_verify_start/on_verify_done` 빈 함수 자리만).
  - `hangul_convert(file: str) -> dict` — `hwp.py convert`, 결과 `converted` 경로.
  - `render_pages(pdf: str, out_dir: str | None = None, zoom: float = 1.3, show: list[int] | None = None, hwpx: str | None = None) -> list` — `render.py` 실행(out_dir 기본 `pdf 폴더/png`). 첫 항목은 dict(`pages: [{page, png, content_end_pct, room_mm}]`, `room_mm`는 `hwpx`를 줬을 때만). `show`의 쪽(최대 4쪽, 넘으면 앞 4쪽과 안내 문구)은 FastMCP `Image(path=…)`로 뒤에 싣는다.
  - `check_pdf(pdf: str, words: list[str] | None = None, from_page: int = 2, src: str | None = None, verbose: bool = False) -> dict` — `ok` = 마지막 줄이 `OK`.
  - `text_diff(before: str, after: str) -> dict` — `same: bool`(출력이 `글 차이 없음`), `diff`.
  - `dump_tables(file: str, fill: bool = False) -> dict`
  - `verify_all(file: str, compare_to: str | None = None, words: list[str] | None = None, from_page: int = 2) -> dict` — 설계 "검증 순서" 1~6. doctor ERROR면 멈추고 나머지는 `"미확인"`. `compare_to`의 쪽수는 `verify_index`에서 SHA로 찾고, 없으면 그것도 `hangul_verify`. 결과 `report`는 설계 "보고" 모양: `file, sha12, doctor, hangul{status, pages_before, pages_after, module_registered_after, existing_hwp_preserved}, pngs, room_mm, check_pdf, text_diff, not_run: [...], todo: "바뀐 쪽 그림(pngs)은 직접 열어 보세요"`.
  - 모듈 상수 `SCRIPT_OPTIONS: dict[str, set[str]]` — 이 모듈이 넘기는 옵션(Task 13 시험용). 예: `"p2s-hwpx-verify/scripts/check_pdf.py": {"--words", "--from-page", "--src", "-v"}`.

- [ ] **Step 1: 실패하는 시험**

```python
def test_body_bottom_from_page_setup(sample_hwpx):
    # create_document 기본 틀의 쪽 설정 값으로 계산한 값과 같아야 한다(시험 안에서 XML을 읽어 기대값 계산)
    assert body_bottom_mm(sample_hwpx) == pytest.approx(expected_from_xml(sample_hwpx), abs=0.1)

def test_doctor_ok(sample_hwpx):
    r = hwpx_doctor(str(sample_hwpx)); assert r["ok"] and r["findings"] is not None

def test_doctor_broken(tmp_path, sample_hwpx):
    broken = make_duplicate_entry_copy(sample_hwpx, tmp_path)       # 같은 이름 항목 두 번
    r = hwpx_doctor(str(broken)); assert not r["ok"] and "duplicate-entry" in json.dumps(r, ensure_ascii=False)

def test_render_pages_images_only_when_asked(long_pdf, tmp_path):
    res = render_pages(str(long_pdf), out_dir=str(tmp_path / "png"))
    assert len(res) == 1 and len(res[0]["pages"]) == 40
    res = render_pages(str(long_pdf), out_dir=str(tmp_path / "png2"), show=[1, 2, 3, 4, 5, 6])
    assert len(res) == 5 and "4쪽" in res[0]["summary"]

def test_check_pdf_words(sample_pdf):
    assert not check_pdf(str(sample_pdf), words=["표"], from_page=1)["ok"]

def test_text_diff_same(sample_hwpx):
    assert text_diff(str(sample_hwpx), str(sample_hwpx))["same"]

@pytest.mark.hangul
def test_hangul_verify_real(sample_hwpx):
    r = hangul_verify(str(sample_hwpx))
    assert r["ok"] and r["pages"] >= 1 and r["module_registered_after"] is False and r["existing_hwp_preserved"]

@pytest.mark.hangul
def test_verify_all_reports_not_run_on_doctor_error(tmp_path, sample_hwpx):
    r = verify_all(str(make_duplicate_entry_copy(sample_hwpx, tmp_path)))
    assert "hangul" in r["report"]["not_run"]
```

- [ ] **Step 2: 실패 확인** → FAIL.
- [ ] **Step 3: `pagefit.py`·`tools_verify.py` 구현, `server.py`에서 `tools_verify.register` 호출**
- [ ] **Step 4: 통과 확인** — 기본 시험 PASS, 이어서 `P2S_TEST_HANGUL=1`로 `-m hangul` PASS(사용자 PC, 사용자 세션에서).
- [ ] **Step 5: 커밋** — `feat(mcp): verification tools and verify_all`.

---

### Task 6: 작업 폴더 도구

**Files:**
- Create: `mcp/p2s_mcp/jobs.py`, `mcp/tests/test_jobs.py`
- Modify: `mcp/p2s_mcp/server.py`

**Interfaces:**
- Consumes: `paths.*`, `guards.check_output`, `results.logged`/`sha12`
- Produces (도구, 묶음 `core`):
  - `resolve_job(job: str) -> Path` — `"05"`, `"5"`, 폴더 이름 전체, 절대 경로를 받는다. 못 찾거나 여럿이면 `FileNotFoundError("…작업 목록: 01_…, 02_…")`.
  - `job_list() -> dict` — `jobs: [{name, path, handoff_head}]`(HANDOFF.md 첫 5줄).
  - `job_new(name: str) -> dict` — `tools/new-job.ps1`과 같은 규칙: `\ / : * ? " < > |` 빼기, 공백 하나로, 끝 점 빼기, 번호 = 기존 최대 + 1(두 자리), `원본/ 결과/ 참고/` 만들기. 빈 이름은 오류.
  - `job_files(job: str) -> dict` — `원본/결과/참고` 각각 `[{name, size, mtime, sha12}]`(수정시각 새 것부터).
  - `next_version_path(job: str, title: str, ext: str = "hwpx", date: str | None = None) -> dict` — `결과/` 안 `^\d{8}_<제목>_v(\d+)` 중 가장 큰 N(날짜·뒤 꼬리 무관) + 1. 날짜 기본 오늘(`YYYYMMDD`). 돌려주는 경로는 `check_output`을 통과한다.
  - `read_handoff(job: str) -> dict`
  - `open_for_user(path: str) -> dict` — `os.startfile`. 이름에 `·`가 있으면 `mcp_dir()/open/<작업 번호>_<v번호 또는 'doc'>.<확장자>` 사본을 열고 결과에 "사본을 열었어요. 거기서 고치면 사본에 저장돼요"를 적는다. 도구 설명에 "사용자가 열어 달라고 할 때만"을 적는다.

- [ ] **Step 1: 실패하는 시험**

```python
def test_job_new_numbers_and_cleans(kit_tmp):
    r = job_new('학교 "폭력" 예방 계획서.')
    assert Path(r["path"]).name == "02_학교 폭력 예방 계획서"
    assert {p.name for p in Path(r["path"]).iterdir()} == {"원본", "결과", "참고"}

def test_job_new_empty_name(kit_tmp):
    assert not job_new(' :*? ')["ok"]

def test_next_version_across_dates(kit_tmp):
    d = kit_tmp.job / "결과"
    (d / "20261124_계획서_v1.hwpx").write_bytes(b"x"); (d / "20261125_계획서_v3_최종.hwpx").write_bytes(b"x")
    assert next_version_path("01", "계획서", date="20261128")["path"].endswith("20261128_계획서_v4.hwpx")

def test_resolve_job_by_number(kit_tmp):
    assert resolve_job("1").name == "01_시험 작업·가"

def test_job_files_lists_hash(kit_tmp):
    (kit_tmp.job / "원본" / "양식.hwpx").write_bytes(b"abc")
    [f] = job_files("01")["원본"]
    assert f["sha12"] == hashlib.sha256(b"abc").hexdigest()[:12]

def test_open_for_user_middle_dot_copies(kit_tmp, monkeypatch):
    opened = []; monkeypatch.setattr(os, "startfile", opened.append)
    f = kit_tmp.job / "결과" / "신청서·계획서_v2.hwpx"; f.write_bytes(b"x")
    r = open_for_user(str(f))
    assert "·" not in Path(opened[0]).name and "사본" in r["summary"]
```

- [ ] **Step 2: 실패 확인** → FAIL.
- [ ] **Step 3: `jobs.py` 구현, 등록**
- [ ] **Step 4: 통과 확인** → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): job folder tools`.

---

### Task 7: 미리보기 — 위치 뽑기와 상태

**Files:**
- Create: `mcp/p2s_mcp/preview_layout.py`, `mcp/p2s_mcp/preview.py`
- Create: `mcp/tests/test_preview_layout.py`, `mcp/tests/test_preview_state.py`

**Interfaces:**
- Consumes: `pagefit.room_by_page`, `paths.runtime_dir`, `jobs.resolve_job`
- Produces (`preview_layout.py`, 시험판 `preview_select_demo.py`의 `layout()`을 바탕으로):
  - `hwpx_table_heads(hwpx: Path) -> list[str]` — 문서 순서대로 표마다 첫 줄 칸 글(공백 없앤 것).
  - `page_layout(page: pymupdf.Page) -> dict` — `tables[{t, b, rows, cols, head, col_names}]`, `cells[{t, r, c, b, x}]`, `lines[{b, x, top}]`, `words[{b, x, k}]`(위→아래, 왼쪽→오른쪽 정렬), `imgs[{b, w, h, top, left, near}]`. `b`는 쪽 크기 대비 비율 `[x0, y0, x1, y1]`. `col_names`는 첫 줄 칸 글.
  - `assign_doc_numbers(pages: list[dict], heads: list[str]) -> None` — 쪽 순서대로 PDF 표의 첫 줄 글을 `heads`와 맞춰 `tables[i]["doc"]`(문서 전체 표 번호, 1부터)를 넣는다. 다음 쪽에 머리줄이 반복된 나뉜 표는 같은 번호. 못 맞추면 `None`.
- Produces (`preview.py`):
  - `preview_dir(job: str) -> Path` = `runtime_dir()/미리보기/<작업 폴더 이름>`
  - `set_status(job: str, status: str, note: str | None = None, timer: bool = False) -> None` — `state.json`·`state.js`의 `seq`만 올리고 `status`, `note`(None이면 그대로), `status_since`(timer면 지금 시각 ms, 아니면 null)를 바꾼다.
  - `publish(job: str, pdf: Path, hwpx: Path | None, label: str, title: str) -> dict` — 쪽 그림(zoom 1.6)을 `s<NNN>/p<k>.png`로, `page_layout` + `assign_doc_numbers` + 쪽마다 `room_mm`, 직전 publish와 쪽 그림 비교로 `marks`(`""|"changed"|"new"`), `seq`·`pub_seq` 올림, 오래된 `sNNN`은 최근 10개만 남김. 정적 화면 파일이 없거나 판이 다르면 복사(Task 8).
  - `label_of(path: Path) -> str` — 파일 이름의 `_v(\d+)` → `"v13"`, 없으면 stem 앞 20자.
  - state 모양: `{seq, pub_seq, label, title, time, status, note, status_since, pages: [{no, src, room_mm, tables, cells, lines, words, imgs}], marks, prev_label, prev_count}`

- [ ] **Step 1: 실패하는 시험**

```python
def test_layout_finds_table_and_cells(sample_pdf):
    lay = page_layout(pymupdf.open(sample_pdf)[1])
    assert len(lay["tables"]) == 1 and len(lay["cells"]) == 9
    assert all(0 <= v <= 1 for c in lay["cells"] for v in c["b"])

def test_words_sorted_top_to_bottom(sample_pdf):
    ws = page_layout(pymupdf.open(sample_pdf)[0])["words"]
    assert [w["b"][1] for w in ws] == sorted(w["b"][1] for w in ws)

def test_doc_numbers_with_repeated_header():
    pages = [{"tables": [{"head": "가나"}, {"head": "순내용"}]}, {"tables": [{"head": "순내용"}, {"head": "다라"}]}]
    assign_doc_numbers(pages, ["가나", "순내용", "다라"])
    assert [t["doc"] for p in pages for t in p["tables"]] == [1, 2, 2, 3]

def test_publish_marks_changed_page(kit_tmp, sample_pdf, tmp_path):
    publish("01", sample_pdf, None, "v1", "시험")
    st = publish("01", edited_copy_of(sample_pdf, page=2, tmp=tmp_path), None, "v2", "시험")
    assert st["marks"] == ["", "changed"] and st["prev_label"] == "v1"

def test_status_keeps_pages(kit_tmp, sample_pdf):
    publish("01", sample_pdf, None, "v1", "시험")
    set_status("01", "한글로 열어 확인 중", "2쪽 표 고친 판", timer=True)
    st = json.loads((preview_dir("01") / "state.json").read_text(encoding="utf-8"))
    assert st["pub_seq"] == 1 and st["seq"] == 2 and st["status_since"] and st["pages"]

def test_publish_40_pages_under_60s(kit_tmp, long_pdf):
    t = time.time(); publish("01", long_pdf, None, "v1", "긴 문서"); assert time.time() - t < 60

def test_label_of():
    assert label_of(Path("20261128_계획서_v13.hwpx")) == "v13"
```

- [ ] **Step 2: 실패 확인** → FAIL.
- [ ] **Step 3: 두 모듈 구현**
- [ ] **Step 4: 통과 확인** → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): preview layout extraction and state`.

---

### Task 8: 미리보기 화면, 도구, 한글 확인과 잇기

**Files:**
- Create: `mcp/p2s_mcp/preview_static/index.html`, `mcp/p2s_mcp/preview_static/app.js`
- Create: `mcp/p2s_mcp/tools_preview.py`, `mcp/tests/test_preview_page.py`
- Modify: `mcp/p2s_mcp/tools_verify.py`(훅 연결), `mcp/p2s_mcp/server.py`

**Interfaces:**
- Consumes: `preview.set_status/publish/preview_dir/label_of`, state 모양(Task 7)
- Produces:
  - 화면(시험판 `preview_select_demo.py`의 HTML·JS를 두 파일로 옮기고 아래를 고친다):
    - `state.js?t=…`를 2초마다 다시 읽는다. `pub_seq`가 바뀌면 쪽을 다시 그리고 "새 판이 나왔어요" 알림, `seq`만 바뀌면 머리 두 줄만 바꾼다.
    - 맨 위 초록 줄: 첫 줄 `status`(+ `status_since`가 있으면 "(N분 N초째)"를 1초마다), 둘째 줄 `note`.
    - 판 이름·문서 이름·시각·쪽수(직전→이번, 다르면 주황 경고)·바뀐 쪽·쪽마다 "남은 곳 N mm".
    - 누르기(칸·글 줄·그림), 칸 두 번 누르기(표 전체), 끌기(영역), 요소 목록(쪽 탭, 표→칸 펼치기, 그림, 글 줄; 올리면 빛남, 누르면 고르고 복사), `크게 보기`.
    - 복사 글 모양(첫 줄 공통 `[미리보기 <판> · <문서>]`):
      - 칸: `<쪽>쪽 표<doc> <r>줄 <c>칸(<칸 이름>)  (표 첫 줄: …)` + `칸 글: "…"` — `doc`이 없으면 `표<쪽 안 번호>(쪽 안 순서)`.
      - 표 전체: `<쪽>쪽 표<doc> 전체 (<n>줄)  (표 첫 줄: …)`
      - 글 줄: `<쪽>쪽 글 줄 (위에서 <mm>mm)` + `글: "…"`
      - 그림: `<쪽>쪽 그림 (가로 <w>mm × 세로 <h>mm, 위에서 <top>mm · 왼쪽에서 <left>mm)` + `옆 글: "…"`
      - 끌기: `<쪽>쪽 끌어 고른 곳 (위에서 a~b mm, 표<doc> x~y줄 <c1>~<c2>칸(<칸 이름들>))` + 글(위→아래 정렬, 600자까지). 고른 넓이가 쪽의 60% 이상이면 글 대신 `요약: 표 N개(첫 줄 …), 글 줄 M개, 그림 K개`.
    - 클립보드: `navigator.clipboard.writeText`, 안 되면 숨은 `textarea` + `execCommand('copy')`, 그래도 안 되면 띠에 "직접 골라 복사해 주세요".
    - 창을 스스로 앞으로 가져오거나 새 창을 열지 않는다.
  - `tools_preview.py` (묶음 `core`): `preview_open(job: str) -> dict`(화면 파일 준비 후 `os.startfile(index.html)`; "사용자가 켜 달라고 했을 때만" 설명), `preview_status(job: str, status: str, note: str | None = None) -> dict`.
  - 훅: `hangul_verify`가 작업 파일이면 시작 때 `set_status(job, "한글로 열어 확인 중", timer=True)`, 성공하면 `publish(job, pdf, file, label_of(file), <작업 이름>)` 뒤 `set_status(job, f"확인 끝 — {label} · 쪽수 {pages}")`, 실패하면 `set_status(job, "실패 — <요약>")`.

- [ ] **Step 1: 실패하는 시험**

```python
def test_js_syntax():
    assert subprocess.run(["node", "--check", str(STATIC / "app.js")]).returncode == 0

def test_copy_formats_in_js():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for s in ["끌어 고른 곳", "표 첫 줄:", "전체 (", "옆 글:", "요약: 표"]:
        assert s in js

def test_preview_open_prepares_files(kit_tmp, sample_pdf, monkeypatch):
    monkeypatch.setattr(os, "startfile", lambda p: None)
    preview_open("01")
    assert (preview_dir("01") / "index.html").exists() and (preview_dir("01") / "app.js").exists()

@pytest.mark.browser
def test_page_renders_headless(kit_tmp, sample_pdf):
    publish("01", sample_pdf, None, "v1", "시험")
    dom = edge_dump_dom(preview_dir("01") / "index.html")    # Start-Process msedge --headless=new --dump-dom (시험판과 같은 방식)
    assert dom.count("<figure") == 2 and 'class="el cell"' in dom and 'id="panel"' in dom

@pytest.mark.hangul
def test_verify_updates_preview(kit_tmp, sample_hwpx):
    f = kit_tmp.job / "결과" / "20261128_시험_v1.hwpx"; shutil.copy(sample_hwpx, f)
    hangul_verify(str(f))
    st = json.loads((preview_dir("01") / "state.json").read_text(encoding="utf-8"))
    assert st["label"] == "v1" and st["status"].startswith("확인 끝")
```

- [ ] **Step 2: 실패 확인** → FAIL.
- [ ] **Step 3: 화면 두 파일, `tools_preview.py`, 훅 구현**
- [ ] **Step 4: 통과 확인** — 기본 PASS, `P2S_TEST_BROWSER=1 -m browser` PASS, `P2S_TEST_HANGUL=1 -m hangul` PASS.
- [ ] **Step 5: 사용자와 눈으로 확인** — 시험 사본(`.runtime/hwp/mcp_test/v14.hwpx`를 `kit_tmp`가 아닌 실제 `.runtime` 시험 작업으로)으로 미리보기를 켜고, 사용자에게 누르기·끌기·요소 목록·흐른 시간 표시를 보여 준다. 고칠 점은 이 작업 안에서 고친다.
- [ ] **Step 6: 커밋** — `feat(mcp): preview page, selection copy, element list`.

---

### Task 9: 올해용·도식·협업 위치 도구

**Files:**
- Create: `mcp/p2s_mcp/tools_docs.py`, `mcp/tests/test_tools_docs.py`
- Modify: `mcp/p2s_mcp/server.py`

**Interfaces:**
- Consumes: `runner.run_script`, `guards.check_output`, `com_lock.hangul_lock`, `results.*`
- Produces (묶음 `extra`; 쓰는 도구는 출력 경로를 `check_output`):
  - `hwpx_outline(file: str) -> dict`, `hwpx_styles(file: str) -> dict`
  - `mark_edits(input: str, edits: dict, output: str) -> dict` — `edits`를 `mcp_dir()/tmp/<uuid>.json`에 써서 넘긴다. 결과에 "지운 글자는 파랗게 표시할 수 없어요" 안내.
  - `finalize_black(input: str, output: str, color: str = "#0000FF") -> dict`
  - `wrap_estimate(lines: list[str], cap1: float = 33.0, cap2: float = 31.3, prefix: str | None = None, show_all: bool = False) -> dict`
  - `diagram_demo(base: str, output: str) -> dict`
  - `run_build_script(script: str, args: list[str] | None = None, outputs: list[str] | None = None, timeout: int = 600) -> dict` — `script`는 `jobs_dir()` 또는 `runtime_dir()` 안의 `.py`만. `extra_paths` = `p2s-hwpx-diagram/scripts`, `hwpx/scripts`, `p2s-hwpx-verify/scripts`, `p2s-updating-yearly-hwp-docs/scripts`. `hangul_lock` 안에서 실행. `outputs`는 미리 `check_output`. 설명: "즉석에서 짠 스크립트도 이 도구로 돌리면 원본 보호가 걸려요".
  - `hwpx_inventory(file: str, output: str | None = None) -> dict`
  - `SCRIPT_OPTIONS` (Task 13용)

- [ ] **Step 1: 실패하는 시험**

```python
def test_mark_edits_blue(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "v2.hwpx"
    r = mark_edits(str(sample_hwpx), {"color": "#0000FF", "edits": [{"old": FIRST_WORD, "new": [["바뀜", True]]}]}, str(out))
    assert r["ok"] and out.exists()

def test_mark_edits_refuses_original(sample_hwpx, kit_tmp):
    r = mark_edits(str(sample_hwpx), {"edits": []}, str(kit_tmp.job / "원본" / "x.hwpx"))
    assert not r["ok"] and "원본" in r["summary"]

def test_run_build_script_only_inside_kit(tmp_path):
    s = tmp_path / "b.py"; s.write_text("print(1)")
    assert not run_build_script(str(s))["ok"]

def test_run_build_script_can_import_objkit(kit_tmp):
    s = kit_tmp.runtime / "b.py"; s.write_text("import hwpx_objkit, edit_hwpx; print('ok')")
    assert run_build_script(str(s))["stdout"].strip() == "ok"

def test_wrap_estimate_flags_short_tail():
    r = wrap_estimate(["가" * 34])
    assert r["ok"] and "가" in r["stdout"]

def test_inventory(sample_hwpx, kit_tmp):
    out = kit_tmp.runtime / "inv.json"
    assert hwpx_inventory(str(sample_hwpx), str(out))["ok"] and json.loads(out.read_text(encoding="utf-8"))["objects"]
```

- [ ] **Step 2: 실패 확인** → FAIL.
- [ ] **Step 3: 구현, 등록**
- [ ] **Step 4: 통과 확인** → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): yearly, diagram, inventory tools and build-script runner`.

---

### Task 10: 외부 `hwpx` 스킬 도구

**Files:**
- Create: `mcp/p2s_mcp/tools_hwpx.py`, `mcp/tests/test_tools_hwpx.py`
- Modify: `mcp/p2s_mcp/server.py`

**Interfaces:**
- Consumes: `runner.run_script`, `guards.check_output`, `results.*`
- Produces (묶음 `extra`):
  - 공통 `_run_hwpx(rel: str, positional: list[str], opts: dict[str, Any], extra_args: list[str] | None, write_opts: set[str]) -> dict` — `opts`를 인자로 펼친다(bool은 플래그, list는 반복). `extra_args`는 `ALLOWED[rel]`에 있는 옵션만 받는다(아니면 `GuardError("이 옵션은 MCP로 넘길 수 없어요: …")`). `write_opts`에 든 옵션의 경로 값은 `check_output`.
  - 모든 도구는 마지막 인자로 `extra_args: list[str] | None = None`을 받는다(허용 옵션만 통과).
  - 도구와 옵션(이름은 스크립트 옵션 그대로, `-`→`_`; 파이썬 모듈 이름과 겹치는 `--json` 플래그는 `json_out`):
    - `hwpx_analyze(input, extract_header=None, extract_section=None)` — 쓰기: `--extract-header`, `--extract-section`
    - `hwpx_slots(input, output=None, preview_len=80, no_empty_cells=False, pretty=False)` — 쓰기: `--output`
    - `hwpx_edit(input, output, replace=None, replace_json=None, cell=None, paragraph=None, paragraph_json=None, slot=None, slot_json=None, max_hangul_run=None, allow_over_budget=False)` — 쓰기: `--output`
    - `hwpx_create(input, output, format="auto")` — 쓰기: `--output`
    - `hwpx_build(output, template=None, header=None, section=None, title=None, creator=None)` — 쓰기: `--output`
    - `hwpx_validate(input, layout=False)`
    - `hwpx_text(input, format="plain", include_tables=False, output=None)` — 쓰기: `--output`
    - `hwpx_page_guard(reference, output=None, json_out=False, write_budget=None, budget_profile=None, write_structure=None, structure_profile=None, max_text_delta_ratio=None, max_paragraph_delta_ratio=None, no_strict_paragraph_budget=False, skip_text_drift=False, allow_empty_fill=False, max_empty_fill_chars=None)` — 쓰기: `--write-budget`, `--write-structure` (주의: `--output`은 검사할 결과 파일 = 읽기)
    - `hwpx_content_guard(input, reference=None, max_unchanged_ratio=None, rules=None, forbid=None, forbid_regex=None, require=None, require_regex=None, placeholder_regex=None, no_default_placeholders=False, json_out=False)`
    - `hwpx_finalize(input, output=None, strip_linesegarray=False, layout=False, json_path=None)` — 쓰기: `--output`, `--json`. `--hancom`·`--visible`은 없음(막음).
    - `hwpx_fix_namespaces(input, output)` — `output` 필수(제자리 덮어쓰기 막음). 쓰기: `--output`
    - `gonmun_lint(hwpx=None, file=None, format="json")`
    - `hwpx_pack(input_dir, output)` — 쓰기: 위치 인자 `output`
    - `hwpx_unpack(input, output_dir, pretty=False)` — `output_dir`는 `runtime_dir()` 안의 없는 폴더만(TEMP 금지)
  - `ALLOWED: dict[str, set[str]]`, `BLOCKED = {"hwpx/scripts/finalize_hwpx.py": {"--hancom", "--visible"}}`, `SCRIPT_OPTIONS`(Task 13)

- [ ] **Step 1: 실패하는 시험**

```python
def test_hancom_blocked(sample_hwpx):
    r = hwpx_finalize(str(sample_hwpx), extra_args=["--hancom"])
    assert not r["ok"] and "넘길 수 없어요" in r["summary"]

def test_fix_namespaces_requires_output(sample_hwpx):
    with pytest.raises(TypeError):
        hwpx_fix_namespaces(str(sample_hwpx))

def test_page_guard_write_budget_checked(sample_hwpx, kit_tmp):
    r = hwpx_page_guard(str(sample_hwpx), write_budget=str(kit_tmp.job / "원본" / "b.json"))
    assert not r["ok"] and "원본" in r["summary"]

def test_unpack_only_in_runtime(sample_hwpx, tmp_path):
    assert not hwpx_unpack(str(sample_hwpx), str(tmp_path / "x"))["ok"]

def test_edit_replace_roundtrip(sample_hwpx, kit_tmp):
    out = kit_tmp.job / "결과" / "e.hwpx"
    assert hwpx_edit(str(sample_hwpx), str(out), replace=[f"{FIRST_WORD}=바뀐말"])["ok"]
    assert "바뀐말" in hwpx_text(str(out))["stdout"]

def test_validate_ok(sample_hwpx):
    assert hwpx_validate(str(sample_hwpx))["ok"]
```

- [ ] **Step 2: 실패 확인** → FAIL.
- [ ] **Step 3: 구현, 등록**
- [ ] **Step 4: 통과 확인** → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): wrap external hwpx skill scripts with option allowlist`.

---

### Task 11: 지식 전달, 안내문, 묶음, 키트 밖 조용히

**Files:**
- Create: `mcp/p2s_mcp/knowledge.py`, `mcp/p2s_mcp/instructions.md`, `mcp/tests/test_knowledge_server.py`
- Modify: `mcp/p2s_mcp/server.py`

**Interfaces:**
- Consumes: `paths.skills_dir/kit_root`, 각 `tools_*.register`
- Produces:
  - `list_topics() -> list[dict]` — `.claude/skills/*/SKILL.md`마다 `{name, description(frontmatter), files: [SKILL.md, 딸린 *.md, references/*.md]}` + `{"name": "rules", files: ["AGENTS.md"]}` + `{"name": "handoff-template", files: ["HANDOFF.template.md"]}`.
  - `read_topic(name: str, file: str | None = None) -> str` — 없는 주제·파일은 주제 목록을 담은 `FileNotFoundError`. 키트 밖 경로(`..`)는 거절.
  - 도구 `guide(topic: str | None = None, file: str | None = None) -> dict` (묶음 `core`) — 주제 없으면 목록.
  - 자료: `p2s://skills/{name}/{file}`(템플릿), `p2s://rules`, `p2s://examples/{name}`(예제 스크립트: `example-gasanjeom/build.py`·`content.py`, `example_demo.py`), `p2s://hwpx-templates`(양식 틀 이름 목록).
  - 프롬프트: 스킬마다 하나(이름 = 스킬 이름), 인자 `job`(선택). 내용 = 그 스킬 `SKILL.md` + "지금 작업: 작업/<job>/" 한 줄.
  - `instructions.md` — 2,000자 안팎(시험으로 2,200자 이하 강제). 담을 것: 한국어로 쉽게; 보기·고치기 구분; 원본 안 고침·덮어쓰지 않음(MCP가 막음); 끝났다고 말하기 전에 `verify_all`과 바뀐 쪽 그림 직접 보기; 일 종류별로 먼저 `guide`로 읽을 스킬 지도(올해용→`p2s-updating-yearly-hwp-docs`, 보고서→`p2s-hangul-report`, 도식→`p2s-hwpx-diagram`, 위치 이름→`p2s-hwpx-collaboration-map`, 검증→`p2s-hwpx-verify`, 인계→`p2s-continue-work-in-other-agent`, 편집 기본→`hwpx`); **도구가 안 맞거나 실패하면 같은 도구를 되풀이하지 말고 직접 스크립트로 풀고 `note_improvement`로 남긴다**; 미리보기에서 붙여 넣은 위치 글을 받으면 먼저 그 자리와 지금 글을 되짚는다; 새 판을 만들기 직전에 `job_files`로 최신 파일의 수정시각·해시를 보고 사용자가 고친 판이면 그것을 기준으로 삼는다; 사용자 화면 조작 금지(미리보기·파일 열기는 요청 때만).
  - `build_server(cwd: Path | None = None, env: Mapping[str, str] | None = None) -> FastMCP` 최종형:
    - `P2S_MCP_TOOLS` = `all`(기본) | `core` — `core`면 `extra` 묶음 도구를 등록하지 않는다.
    - `P2S_MCP_REQUIRE_KIT_CWD=1`이고 `cwd`가 `kit_root()` 밖이면 안내문 빈 글, 도구·자료·프롬프트 하나도 없음(Codex 전역 등록일 때 Task 0 결과에 따라 Codex 설정에 넣는다).

- [ ] **Step 1: 실패하는 시험**

```python
def test_topics_cover_all_skills():
    names = {t["name"] for t in list_topics()}
    assert {"p2s-hwpx-verify", "p2s-updating-yearly-hwp-docs", "p2s-hangul-report", "p2s-hwpx-diagram",
            "p2s-hwpx-collaboration-map", "p2s-continue-work-in-other-agent", "hwpx", "rules"} <= names

def test_read_topic_is_live(tmp_path, monkeypatch):     # 복사본이 아니라 제자리 파일
    fake = make_fake_skill(tmp_path, "p2s-x", "처음"); monkeypatch.setenv("P2S_KIT_ROOT", str(fake.root))
    assert "처음" in read_topic("p2s-x"); fake.skill_md.write_text(FRONT + "바뀜", encoding="utf-8")
    assert "바뀜" in read_topic("p2s-x")

def test_read_topic_rejects_escape():
    with pytest.raises(FileNotFoundError):
        read_topic("p2s-hwpx-verify", "../../../AGENTS.md")

def test_instructions_length_and_fallback_rule():
    text = (PKG / "instructions.md").read_text(encoding="utf-8")
    assert len(text) <= 2200 and "직접 스크립트" in text and "note_improvement" in text

def test_core_group_hides_extra():
    names = tool_names(build_server(env={"P2S_MCP_TOOLS": "core"}))
    assert "verify_all" in names and "hwpx_edit" not in names

def test_quiet_outside_kit(tmp_path):
    s = build_server(cwd=tmp_path, env={"P2S_MCP_REQUIRE_KIT_CWD": "1"})
    assert tool_names(s) == set() and not s.instructions

def test_all_tools_registered():
    assert len(tool_names(build_server())) >= 40
```

- [ ] **Step 2: 실패 확인** → FAIL.
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): skill knowledge, instructions, tool groups, quiet outside kit`.

---

### Task 12: 보완 기록과 점검

**Files:**
- Create: `mcp/p2s_mcp/improve.py`, `mcp/tests/test_improve.py`
- Create: `docs/MCP_보완목록.md`, `mcp/CHANGELOG.md`
- Modify: `mcp/p2s_mcp/server.py`

**Interfaces:**
- Consumes: `usage_log`의 기록 파일, `paths.kit_root`
- Produces (묶음 `core`):
  - `note_improvement(tool: str, problem: str, workaround: str, script: str | None = None) -> dict` — `docs/MCP_보완목록.md` 표에 `| 날짜 | 도구 | 무엇이 안 됐나 | 어떻게 풀었나 | 쓴 스크립트 위치 | 처리 |` 한 줄 덧붙임(처리 칸은 빈칸). 글에 `작업/NN_이름` 꼴이 있으면 `작업/NN`으로 줄이고, 결과에 "학교·사람 이름이 없는지 확인해 주세요" 안내. 결과 `pending`(처리 안 된 줄 수).
  - `review_improvements() -> dict` — 사용 기록에서 도구별 호출 수·실패율·평균 시간, 한 번도 안 쓰인 도구(등록 목록과 비교), 보완 목록의 처리 안 된 줄, `suggestions`(선택지 문장). 설계 기준: 처리 안 된 줄이 5개 이상이면 `due: true`.
  - `docs/MCP_보완목록.md` 첫머리: 쓰는 법(형식, 개인정보 금지, 승격 기준 "두 작업 이상 또는 사용자 요청", 정리 기준 "작업 다섯 개 동안 0회 → 기본 묶음에서 빼자고 제안, 지우지 않음").
  - `mcp/CHANGELOG.md`: `## 0.1.0 (날짜)` 첫 판 내용.

- [ ] **Step 1: 실패하는 시험**

```python
def test_note_appends_row_and_shortens_job(tmp_kit_docs):
    r = note_improvement("hangul_verify", "작업/04_예시 평가 2학기 정리 파일에서 시간 초과", "직접 hwp.py 실행")
    row = tmp_kit_docs.read_text(encoding="utf-8").splitlines()[-1]
    assert "작업/04" in row and "예시 평가" not in row and r["pending"] == 1

def test_review_due_after_five(tmp_kit_docs):
    for i in range(5): note_improvement("t", f"문제{i}", "풂")
    assert review_improvements()["due"] is True

def test_review_lists_unused_tools(kit_tmp):
    log_call("hwpx_doctor", True, 0.1, None, None)
    assert "hwpx_edit" in review_improvements()["unused"]
```

- [ ] **Step 2: 실패 확인** → FAIL.
- [ ] **Step 3: 구현, 등록, 두 문서 만들기**
- [ ] **Step 4: 통과 확인** → PASS.
- [ ] **Step 5: 커밋** — `feat(mcp): improvement notes and review`.

---

### Task 13: 옵션 어긋남 시험

**Files:**
- Create: `mcp/tests/test_option_sync.py`

**Interfaces:**
- Consumes: `tools_verify.SCRIPT_OPTIONS`, `tools_docs.SCRIPT_OPTIONS`, `tools_hwpx.SCRIPT_OPTIONS`·`BLOCKED`

- [ ] **Step 1: 시험 작성** — 스크립트마다 실제 옵션을 모은다. `argparse`를 쓰는 스크립트는 `python -X utf8 <script> --help` 출력에서 `--[a-z][a-z0-9-]*`(짧은 옵션 `-o` 등은 긴 이름으로 셈), 그렇지 않은 스크립트(`check_pdf.py`, `dump_tables.py`, `finalize_black.py`, `wrap_est.py`, `render.py`, `mark_edits.py`, `outline.py`, `styles.py`, `textdiff.py`, `hwp.py`, `example_demo.py`)는 소스의 `"--…"`·`"-v"`·`"-a"` 문자열에서 모은다. 단언: `실제 옵션 − BLOCKED == SCRIPT_OPTIONS[스크립트]`. 실패 메시지는 "스크립트 <이름>에 옵션 <x>가 생겼어요(없어졌어요). MCP 도구 정의도 고치고 /mcp에서 다시 연결해 주세요".
- [ ] **Step 2: 돌려 확인** — `pytest mcp/tests/test_option_sync.py -q` → PASS. 일부러 `SCRIPT_OPTIONS` 하나에서 옵션 하나를 빼 FAIL이 나오는지 보고 되돌린다.
- [ ] **Step 3: 커밋** — `test(mcp): script option sync check`.

---

### Task 14: 스킬·규칙·README·setup 반영

**Files:**
- Modify: `.claude/skills/p2s-*/SKILL.md`(5개: verify, updating-yearly, diagram, collaboration-map, hangul-report), `AGENTS.md`, `README.md`, `setup.ps1`, `requirements.txt`
- Test: `mcp/tests/test_docs_links.py`

**Interfaces:**
- Consumes: 모든 도구 이름(Task 5~12)

- [ ] **Step 1: 시험** — `test_docs_links.py`: 각 `SKILL.md`·`AGENTS.md`·`README.md`에 나오는 MCP 도구 이름(백틱 안 `snake_case` 중 등록 목록에 있는 형태)이 모두 `build_server()` 도구 목록에 있는지, `SKILL.md`마다 명령줄 안내(`.venv/Scripts/python.exe` 또는 `"$PY"`)가 남아 있는지. → 먼저 FAIL(아직 도구 이름 없음) 확인은 생략 가능, 쓴 뒤 PASS.
- [ ] **Step 2: `SKILL.md`** — 각 명령 안내 블록 위에 한 줄: "MCP(`p2s-hangul`)가 연결돼 있으면 `<도구>`를 쓴다. 없거나 안 맞으면 아래 명령." 내용은 그 외 바꾸지 않는다. verify 스킬에는 `verify_all`과 미리보기(`preview_open`, 붙여 넣은 위치 글 처리) 한 문단.
- [ ] **Step 3: `AGENTS.md`** — "MCP" 절(10줄 안): 무엇이 있는지, 쓰기 규칙을 MCP가 막는다, 지름길이지 유일한 길이 아니다(막히면 직접 스크립트 + `note_improvement`), 미리보기 고르기 글을 받으면 되짚기, 작업 마무리 때 보완 점검이 `due`면 사용자에게 요약.
- [ ] **Step 4: `README.md`** — 구성(`mcp/`, `docs/MCP_*.md`), 새 컴퓨터 준비(setup이 MCP 설치·등록), 다시 연결하는 법(Claude `/mcp`, Codex 새로 켜기, 스크립트 안쪽만 고치면 필요 없음), 고치고 올리기(옵션 바꾸면 `test_option_sync`).
- [ ] **Step 5: `setup.ps1`** — 단계 추가: `requirements.txt` 설치에 이어 `pip install -e mcp`; Claude 등록은 Task 0 결과 방식; Codex 설정은 넣을 내용을 출력하고 `Read-Host` 없이 "직접 넣거나 -RegisterCodex로 다시 실행"(스위치 `-RegisterCodex`일 때만 사용자 설정 파일에 추가, 이미 있으면 그대로). 끝에 `python -X utf8 -m pytest mcp/tests -q` 기본 시험 실행.
- [ ] **Step 6: 확인** — `pytest mcp/tests -q` PASS. `pwsh -NoProfile -File setup.ps1 -SkipVenv`가 오류 없이 끝나는지.
- [ ] **Step 7: 커밋** — `docs(mcp): skills, rules, readme, setup`.

---

### Task 15: 실제 파일로 받아들이기 시험과 합치기

**Files:**
- Modify: `docs/MCP_설계.md`(결과 기록), `mcp/CHANGELOG.md`

- [ ] **Step 1: 시험 사본 준비** — 실제 결과 파일 사본만 쓴다: 03 작업 최종 `.hwpx` 1개, 04 작업 평가서 2개를 `.runtime/hwp/mcp_accept/`로 복사(원본 경로는 건드리지 않음). 각 파일의 SHA256을 적어 둔다.
- [ ] **Step 2: 명령줄 = MCP 대조** — 각 파일에 `hwpx_doctor`, `dump_tables`, `text_diff`(두 판), `check_pdf`(같은 PDF), `hwpx_inventory`, `hwpx_text`를 명령줄과 MCP로 돌려 결과 글이 같은지 비교. 다르면 고친다.
- [ ] **Step 3: Claude Code에서 끝까지** — 새 세션에서 시험 사본 하나로: `preview_open` → 사용자가 칸 하나·끌기 하나·요소 목록 하나를 골라 붙여 넣음 → 에이전트가 자리 되짚기 → 작은 수정(사용자가 고른 것) → `verify_all` → 미리보기 갱신·흐른 시간·바뀐 쪽·남은 곳 mm 확인. 쪽을 넘어 나뉜 표와 병합 칸이 있는 문서를 하나 포함한다. 대표 요청("확인해 봐", "올해용으로 바꿔 줘", "표로 도식 만들어 줘")에 스킬이 전처럼 붙는지도 본다.
- [ ] **Step 4: Codex에서** — 같은 사본으로 `verify_all`. COM이 안 되면 원인과 사실을 설계에 적고, 나머지 도구가 되는지 확인.
- [ ] **Step 5: 안전 확인** — 시험 전후 `작업/` 전체 파일 해시가 같다. `HKCU\Software\HNC\HwpAutomation\Modules`에 `FilePathCheckerModule` 값이 없다. 사용자 `Hwp.exe` 목록이 시험 전후 같다. 이 폴더 밖에서 켠 Claude·Codex에 도구가 없다. MCP를 끈 상태(`/mcp`에서 끔)에서도 스킬 명령줄 안내대로 `hwpx_doctor.py`가 돈다.
- [ ] **Step 6: 개인정보 확인** — `git diff main --stat`과 `git diff main`을 읽고, `C:/Users`·`C:\Users` 같은 절대 경로, 학교·사람 이름, 문서 내용이 없는지 본다(`git diff main | grep -nE "C:[/\\\\]Users"` 결과 0줄).
- [ ] **Step 7: 기록과 보고** — 설계 문서에 받아들이기 결과를 적고, `CHANGELOG.md` 날짜를 채운다. 사용자에게 보고: 한 일, 돌린 시험과 결과, 하지 못한 시험(미확인), 사용자가 정할 것.
- [ ] **Step 8: 사용자 확인 뒤 합치기** — 사용자가 승인하면: `git push -u origin mcp` → `git switch main` → `git merge --ff-only mcp` → `git push`. `mcp` 가지는 지우지 않는다.
