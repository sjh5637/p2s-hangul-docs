# p2s 한글 문서작업 키트

학교 업무용 한글(HWP/HWPX) 문서를 Claude Code·Codex와 함께 쓰고 고치는 작업 폴더다. 보고서·계획서·신청서 작업에서 효과가 확인된 절차와 도구, 되풀이된 실수를 막는 규칙을 모았다.

- 작업마다 `작업/NN_이름/` 폴더를 따로 쓴다. 스킬·파이썬 환경·규칙은 하나만 두고 모든 작업이 같이 쓴다.
- 사용자 문서와 작업 상태(`작업/`, `.runtime/`)는 Git에 올리지 않는다.
- Windows와 한글(한컴오피스, 자동화 객체 `HWPFrame.HwpObject`)이 있어야 한글 열기 검증을 할 수 있다.

## 새 컴퓨터에서 시작

```powershell
git clone https://github.com/sjh5637/p2s-hangul-docs.git "업무용 한글 문서작업"
cd "업무용 한글 문서작업"
pwsh -NoProfile -File setup.ps1
```

`setup.ps1`은 다음을 준비한다.
- `.venv`와 패키지(lxml, pymupdf, pillow, pywin32, pyhwpx)
- 외부 `hwpx` 스킬(고정 커밋)
- Codex용 스킬 연결(`.agents/skills`)
- 한글 COM 상태 확인

그다음 `시작.cmd`를 더블클릭하면 작업 목록이 나오고, 고른 작업으로 Claude Code가 열린다.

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
시작.cmd               작업 고르기 메뉴(tools/start.ps1)
tools/new-job.ps1      새 작업 폴더 만들기(번호 자동)
작업/                  작업별 폴더(Git 제외)
setup.ps1, requirements.txt
.claude/skills/        p2s-* 스킬(직접 만든 것). hwpx 는 setup 이 받아 옴
docs/작업분석.md       이 키트를 만든 근거: 무엇을 어디서 가져왔고 무엇을 뺐는지
```

## 고치고 올리기

스킬이나 규칙을 고쳤으면 실제 문서로 한 번 써 본 뒤 커밋한다. 커밋 전에 개인정보(학생·교사 실명, 학교명, PC 경로)가 들어가지 않았는지 확인한다.

## 외부 스킬

- `hwpx` — [Canine89/hwpxskill](https://github.com/Canine89/hwpxskill) 커밋 `cb5f25b`. 라이선스 표기가 없어 이 저장소에 넣지 않고 `setup.ps1`이 원래 저장소에서 받아 온다.
- `humanize-korean` — 전역 설치(이 저장소 밖).
