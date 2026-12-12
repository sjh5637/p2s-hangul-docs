# p2s 한글 문서작업 키트

학교 업무용 한글(HWP/HWPX) 문서를 Claude Code·Codex와 함께 쓰고 고치는 작업 폴더다. 보고서·계획서·신청서 작업에서 효과가 확인된 절차와 도구, 되풀이된 실수를 막는 규칙을 모았다.

- 작업마다 `작업/NN_이름/` 폴더를 따로 쓴다. 스킬·파이썬 환경·규칙은 하나만 두고 모든 작업이 같이 쓴다.
- 사용자 문서와 작업 상태(`작업/`, `.runtime/`)는 Git에 올리지 않는다.
- Windows와 한글(한컴오피스, 자동화 객체 `HWPFrame.HwpObject`)이 있어야 한글 열기 검증을 할 수 있다.

## 새 컴퓨터에서 시작

미리 깔아 둘 것: Git, 파이썬 3.11 이상, Claude Code(또는 Codex), 한글(한컴오피스). 파이썬이 없으면 설치가 멈추고 설치 방법을 알려 준다. 직접 명령을 치기 어려우면 아래 "Claude Code에 붙여 넣어 설치하기"를 쓴다.

```powershell
git clone https://github.com/sjh5637/p2s-hangul-docs.git "업무용 한글 문서작업"
```

탐색기의 "문서"는 OneDrive 문서 백업이 켜져 있으면 `C:\Users\<이름>\OneDrive\문서`를 보여 주고, 위 명령은 `C:\Users\<이름>\Documents`에 받는다. 둘은 다른 폴더라 받은 폴더가 안 보일 수 있다. 원하는 위치로 하려면 그 폴더에서 `git clone ... .`처럼 받거나 `cd`로 먼저 이동한다.

받은 폴더에서 `설치.cmd`를 더블클릭한다. PowerShell 창에서 직접 돌려도 된다.

```powershell
cd "업무용 한글 문서작업"
powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1
```

Windows 기본 PowerShell(5.1)에서도 돌고, PowerShell 7이 있으면 `powershell` 대신 `pwsh`를 써도 된다. `-ExecutionPolicy Bypass`는 스크립트 실행이 막힌 PC에서도 이번 실행만 허용한다. 학교·기관 망에서 패키지 받기가 실패하면 프록시나 방화벽이 pypi.org·github.com을 막았는지 확인한다.

`setup.ps1`은 다음을 준비한다.
- `.venv`와 패키지(lxml, pymupdf, pillow, pywin32, pyhwpx)
- 외부 `hwpx` 스킬(고정 커밋)
- Codex용 스킬 연결(`.agents/skills`)
- MCP 서버(`mcp/`) 설치(`pip install -e mcp`)와 연결 상태 확인, 기본 시험 실행
- 한글 COM 상태 확인

그다음 `시작.cmd`를 더블클릭하면 작업 목록이 나오고, 고른 작업으로 Claude Code가 열린다.

### Claude Code에 붙여 넣어 설치하기

Claude Code(터미널, Claude 앱, VS Code 어디든)의 대화창에 아래 글을 붙여 넣으면 Claude가 받고 설치한다. 설치 위치는 원하는 곳으로 바꿔도 된다.

```text
아래 저장소를 이 PC에 받아 설치해 줘. 명령은 PowerShell로 돌려.
1. 내 문서 폴더(%USERPROFILE%\Documents) 아래에 받아. 이미 "업무용 한글 문서작업" 폴더가 있으면 멈추고 나에게 물어봐.
   git clone https://github.com/sjh5637/p2s-hangul-docs.git "업무용 한글 문서작업"
2. git이나 파이썬 3.11 이상이 없으면 내 허락을 받은 뒤 winget으로 설치해(winget install -e --id Git.Git / winget install -e --id Python.Python.3.12).
3. 받은 폴더에서 powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 을 돌려. 5~10분 걸릴 수 있으니 시간 제한을 10분으로 넉넉히 잡고 끝까지 기다려.
4. 끝나면 "MCP 도구 N개" 줄, 시험 결과, 노란 !! 줄을 그대로 보여 줘. 실패했으면 어느 단계에서 났는지와 오류 원문을 보여 줘. 키트의 스크립트나 설정 파일은 고치지 마.
5. 마지막으로 이 폴더를 Claude Code로 새로 여는 방법을 알려 줘. 지금 대화에는 키트의 MCP와 스킬이 붙지 않는다.
```

설치가 끝나면 지금 대화를 닫고 키트 폴더에서 새로 연다(`시작.cmd`, 또는 아래 "Claude 앱·VS Code에서 쓰기").

### Claude 앱·VS Code에서 쓰기

터미널 대신 Claude 앱(데스크톱)의 Code 화면이나 VS Code에서도 같은 MCP와 스킬이 붙는다. 규칙(CLAUDE.md)·스킬·MCP 설정(`.mcp.json`)을 폴더에서 읽기 때문이다.

- 키트 폴더 맨 위를 연다. Claude 앱은 폴더 고르기에서, VS Code는 "폴더 열기"로 고른다. 하위 폴더(`작업/…`)를 열면 붙지 않는다.
- Claude 앱의 작업트리(worktree, 대화마다 작업 사본을 따로 만드는 기능)는 끈 채로 쓴다. 처음에는 꺼져 있다. 작업 사본에는 `.venv`와 hwpx 스킬이 없어서 MCP와 스킬이 안 붙는다.
- 처음 쓸 때 p2s-hangul MCP를 쓸지 물으면 승인한다. 대화창에 `/mcp`를 쳤을 때 p2s-hangul이 안 보이거나 승인 대기로 나오면, 키트 폴더에서 터미널로 `claude`를 한 번 켜서 승인한 뒤 앱 대화를 새로 연다.
- `시작.cmd` 작업 목록이 없으니 첫 메시지에 "작업 03 이어서 할게"처럼 작업을 말한다. 말하지 않으면 Claude가 목록을 보여 주고 묻는다.

### MCP 연결

MCP 서버 `p2s-hangul`은 스킬의 스크립트를 도구로 내주는 지름길이다. 이 폴더에서 켤 때만 붙고, 다른 폴더의 세션에는 끼어들지 않는다. 연결 설정은 저장소에 들어 있어 따로 등록할 것이 없다.

- Claude Code: 맨 위 `.mcp.json`을 읽는다. 처음 켤 때 한 번 승인 창이 나오면 승인한다. 도구 시간제한 600초는 `.claude/settings.json`에 들어 있다.
- Codex: `.codex/config.toml`을 읽는다. 이 폴더를 Codex에서 한 번 "신뢰"해야 읽는다(처음 켜면 Codex가 묻는다). 터미널에서는 `codex exec --trust`로도 된다. 신뢰는 사용자 설정 `~/.codex/config.toml`에 이 폴더 한 줄로 남는다. 직접 넣기 싫으면 `powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 -RegisterCodex`를 실행한다. 이 스위치를 줄 때만 사용자 설정을 고치며, 고치기 전에 `config.toml.bak-날짜시각` 백업을 만든다.
- Codex는 MCP 도구를 부를 때 승인을 요구할 수 있다. 승인을 묻지 않는 `codex exec`는 이 도구 호출을 거절한다("MCP tool call requires approval"). `codex exec`에는 `--approve-for-me`를 붙이고, 대화창에서는 승인을 물으면 승인한다.
- Codex 데스크톱 앱은 켜질 때 MCP 설정을 한 번 읽는다. 키트를 받거나 신뢰를 정한 뒤에는 앱을 트레이 아이콘까지 완전히 종료하고 다시 열어야 MCP가 붙는다. 앱 대화는 제한된 사용자로 돌아 사용자 폴더 안 파이썬을 직접 못 읽을 수 있다. MCP 도구는 앱이 직접 실행하므로 상관없고, 터미널로 스크립트를 돌릴 때는 샌드박스 밖 실행 승인이 필요하다.
- 한글 열기 검증이 "보안 모듈이 이미 등록돼 있음"으로 멈추면, 다른 한글 자동화가 남긴 값일 수 있다. 오류 문장의 DLL 경로가 이 키트의 `.venv` 안이 아니고 한글 작업이 진행 중이 아니면, 백업(`reg export`)한 뒤 그 값 하나만 지우고 한 번 더 돌린다.
- 두 프로그램 모두 이 폴더 맨 위에서 켜야 붙는다. 하위 폴더에서 켜면 붙지 않으니 `시작.cmd`로 연다(Claude 앱·VS Code는 키트 폴더 맨 위를 연다).

### 리눅스 서버에서(해르메스 등)

한글 프로그램은 Windows에만 있어서, 리눅스에서는 한글로 열어 보는 검증·쪽 그림·PDF 글자 검사·미리보기 창·파일 열기를 하지 못한다. 이 도구들은 그 이유를 알리고 "미확인"으로 남긴다. HWPX 읽기·편집, 정적 검사(`hwpx_doctor`), 글 대조, 표 뽑기, 작업 폴더, 스킬 안내는 그대로 된다. 최종 확인은 PC 한글에서 한다.

```bash
git clone -b mcp https://github.com/sjh5637/p2s-hangul-docs.git p2s-hangul-docs
cd p2s-hangul-docs
mkdir -p 작업 .runtime
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # 한글 COM 패키지는 Windows에서만 깔린다
.venv/bin/pip install -e mcp
git clone https://github.com/Canine89/hwpxskill.git .runtime/hwpxskill-src
git -C .runtime/hwpxskill-src checkout cb5f25b6557b47b0339398d3b5d45a57bdcb4b28
mkdir -p .claude/skills/hwpx && cp -r .runtime/hwpxskill-src/. .claude/skills/hwpx/ && rm -rf .claude/skills/hwpx/.git .runtime/hwpxskill-src
.venv/bin/python -X utf8 tools/mcp_status.py                 # "MCP 도구 N개"가 나오면 켜진다
.venv/bin/python -X utf8 -m pytest mcp/tests/test_non_windows.py -q
```

MCP 설정에는 명령 `<키트 폴더>/.venv/bin/python`, 인자 `-X utf8 -m p2s_mcp`를 넣는다. 스킬은 `.claude/skills/` 아래 폴더를 에이전트의 스킬 폴더에 링크로 잇는다. 전체 시험(`pytest mcp/tests`) 가운데 일부는 Windows 전용이라 리눅스에서 실패할 수 있다.

### MCP 다시 연결

- MCP 서버 코드나 도구 정의(옵션 이름·옵션 추가)를 고친 뒤에는 다시 연결한다. Claude Code는 `/mcp`에서 `p2s-hangul`을 다시 연결하고, Codex는 새로 켠다.
- 스크립트 안쪽(검사 규칙, 버그, 결과 문구)만 고쳤으면 다시 연결하지 않아도 다음 호출부터 반영된다.
- 스크립트가 받는 옵션을 바꿨는데 도구 정의를 안 고쳤으면 `test_option_sync`가 실패해서 알려 준다.

## 쓰는 법

1. `시작.cmd`를 더블클릭한다. 이어서 할 작업은 번호를, 새 작업은 `N`을 누르고 이름을 적는다. 대화 중에 "새 작업 만들어 줘: 이름"이라고 말해도 된다.
2. 그 작업 폴더의 `원본/`에 고칠 문서를, `참고/`에 규정·참고 자료를 넣는다.
3. 하고 싶은 일을 말한다. 맞는 스킬이 붙는다.
4. 결과는 그 작업의 `결과/`에 `YYYYMMDD_제목_vN` 이름으로 쌓인다. 덮어쓰지 않는다.

```
작업/
  01_운영계획서/   원본/ 결과/ 참고/ HANDOFF.md
  02_새 작업/      원본/ 결과/ 참고/
```

창 두 개로 서로 다른 작업을 동시에 해도 된다. 인계 메모(`HANDOFF.md`)가 작업마다 따로 있다. 다 끝난 작업은 폴더째 옮기거나 지우면 된다.

| 이렇게 말하면 | 스킬 |
|---|---|
| "원본 문서를 올해용으로 바꿔 줘. 바뀐 곳만 파란색으로" | `p2s-updating-yearly-hwp-docs` |
| "이 계획서 2쪽으로 줄인 판도 만들어 줘" | `p2s-updating-yearly-hwp-docs` |
| "참고 폴더 규정 보고 보고서 같이 만들자" / "이 보고서 검토해 줘" | `p2s-hangul-report` |
| "이 부분 표로 도식 만들어 줘" / "카드 모양으로 예쁘게" | `p2s-hwpx-diagram` |
| "표랑 칸 이름을 어떻게 부를지 정하자" | `p2s-hwpx-collaboration-map` |
| "안 열려" / "쪽수가 늘었어" / "확인해 봐" | `p2s-hwpx-verify` |
| "코덱스한테 넘길게" / "이어가기 남겨 줘" | `p2s-continue-work-in-other-agent` |
| "AI 티 없애 줘" | 전역 `humanize-korean` |

## 구성

```
AGENTS.md              공통 규칙(Codex가 읽음). 사용자와 일하는 방식, 사실·문체·한글 파일 규칙
CLAUDE.md              @AGENTS.md + Claude 전용
HANDOFF.template.md    Claude ↔ Codex 인계 틀(작업 폴더에 HANDOFF.md로 복사해 씀)
설치.cmd               새 PC 준비(setup.ps1을 더블클릭으로 돌림)
시작.cmd               작업 고르기 메뉴(tools/start.ps1)
tools/new-job.ps1      새 작업 폴더 만들기(번호 자동)
작업/                  작업별 폴더(Git 제외)
setup.ps1, requirements.txt
.claude/skills/        p2s-* 스킬(직접 만든 것). hwpx 는 setup 이 받아 옴
mcp/                   MCP 서버 p2s_mcp(도구·안내·미리보기)와 시험(mcp/tests)
.mcp.json              Claude Code용 MCP 연결 설정
.codex/config.toml     Codex용 MCP 연결 설정
docs/작업분석.md       이 키트를 만든 근거: 무엇을 어디서 가져왔고 무엇을 뺐는지
docs/MCP_*.md          MCP 설계, 구현 계획, 쓰면서 쌓는 보완 목록
```

## 고치고 올리기

스킬이나 규칙을 고쳤으면 실제 문서로 한 번 써 본 뒤 커밋한다. 커밋 전에 개인정보(학생·교사 실명, 학교명, PC 경로)가 들어가지 않았는지 확인한다.

MCP나 스크립트를 고쳤으면 커밋 전에 기본 시험을 돌린다.

```powershell
.venv/Scripts/python.exe -X utf8 -m pytest mcp/tests -q
```

스크립트에 옵션을 넣거나 바꿨으면 `test_option_sync`가 MCP 도구 정의와 어긋난 곳을 알려 준다. 한글 COM이 필요한 시험은 `P2S_TEST_HANGUL=1`, 브라우저가 필요한 시험은 `P2S_TEST_BROWSER=1`일 때만 돈다. 미리보기 화면의 자바스크립트 시험은 Node.js(`node`)가 있을 때만 돌고 없으면 건너뛴다. Node.js는 선택 설치다.

## 외부 스킬

- `hwpx` — [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill) 커밋 `cb5f25b`. 라이선스 표기가 없어 이 저장소에 넣지 않고 `setup.ps1`이 원래 저장소에서 받아 온다.
- `humanize-korean` — 전역 설치(이 저장소 밖).
