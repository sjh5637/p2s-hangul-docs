---
name: p2s-hangul-update-yearly
description: 전년도 한글 문서를 올해 양식과 내용으로 갱신한다. Update annual documents.
---

기본 안내는 한국어로 한다. 영어를 요청하면 영어로 답한다. Respond in English when requested.

# 작년 한글 문서 → 올해용

## 핵심

사실은 근거 자료에서만 가져오고, 바꾼 곳은 사용자가 볼 수 있게 표시하며, 끝나면 한글로 다시 열어 쪽수와 모양을 눈으로 확인한다. 한글 XML 편집 규칙은 `hwpx` 스킬을, 검증은 `p2s-hangul-verify` 스킬을 따른다.

MCP(`p2s-hangul`)가 연결돼 있으면 `hwpx_outline`, `hwpx_styles`, `mark_edits`, `finalize_black`, `wrap_estimate`를 쓰고, 변환은 `hangul_convert`, 검증은 `verify_all`을 쓴다. 없거나 안 맞으면 아래 명령.

```bash
PY=.venv/Scripts/python.exe                          # 저장소 루트(setup.ps1). lxml, pymupdf, 한글 COM
S=.claude/skills/p2s-hangul-update-yearly/scripts
V=.claude/skills/p2s-hangul-verify/scripts             # hwp.py, hwpx_doctor.py, render.py, check_pdf.py
W=.runtime/hwp/<작업이름>                             # 작업 파일은 여기(git 제외)
```

## 순서

1. **올해 사실부터 정한다.** 학교, 학년·반, 기간, 직위를 메모리와 같은 해 다른 프로젝트 자료(보고서 `CLAUDE.md` 등)에서 확인한다. 작년 문서의 학교명과 학교 단위 활동(스포츠클럽, 또래 중재자 등)은 올해도 맞는지 따로 확인한다. 근거가 없으면 `[확인 필요: …]`로 적는다.
2. **변환:** `"$PY" -X utf8 $V/hwp.py convert 원본.hwp $W/a1` 명령으로 `converted.hwpx`를 만든다. HWPX는 TEMP에 풀지 않고 zipfile로 메모리에서 다룬다(TEMP에 푼 파일은 자동 정리로 사라진 적이 있다).
3. **구조 보기:** `outline.py 파일.hwpx`로 문단·표·run을 보고, `styles.py 파일.hwpx`로 글자 모양, 줄 간격, 표 높이를 본다.
4. **검토용 초안(파란색):** 바꿀 곳을 `edits.json`에 적고 `mark_edits.py in.hwpx edits.json out.hwpx`를 실행한다. 지운 글자는 파랗게 표시할 수 없으므로 보고할 때 따로 적는다.
5. **최종본:** 사용자가 고친 파일은 덮어쓰지 않고 새 버전을 만든다.
   - 표지 목록과 본문 소제목의 번호·문구가 일대일로 맞는지 대조한다.
   - 문장 끝(~함), 맞춤법, 번역투를 다듬는다.
   - 파란 글자는 `finalize_black.py`로 검게 바꾼다.
6. **쪽수 정한 판:** `example-gasanjeom/`처럼 본문 틀 표를 쪽마다 새로 짠다. 줄을 넣기 전에 `wrap_est.py`로 줄바꿈과 높이를 어림한다.
7. **검증(매번 한다, 자세한 것은 `p2s-hangul-verify`):**
   - `$V/hwpx_doctor.py out.hwpx`로 열림 실패 원인을 먼저 검사한다.
   - `$V/hwp.py verify out.hwpx $W/v1`로 한글에서 열어 쪽수를 확인한다.
   - `$V/render.py $W/v1/result.pdf $W/png`로 쪽 그림을 만든다.
   - `$V/check_pdf.py $W/v1/result.pdf --words 작년학교명,확인 필요 --src out.hwpx`로 남은 낱말과 색, 낱말 중간 줄바꿈을 검사한다. 초안이면 파란 색이 잡히는 것이 정상이고, 최종본이면 OK가 나와야 한다.
   - 그림(PNG)을 Read로 직접 본다.
8. **저장:** `결과/YYYYMMDD_제목(이름)_vN_설명.hwpx`와 같은 이름의 `_미리보기.pdf`를 둔다. 사용자에게는 바꾼 것과 확인할 것만 짧게 알린다. `.hwp`가 필요하면 한글에서 "다른 이름으로 저장"하도록 안내한다.

## 한글 배치 수치

휴먼명조 13pt, 자간 -4%, 줄 간격 160%, 칸 너비 41702 기준이다.

| 항목 | 값 |
|---|---|
| 한 줄 높이 / 줄 간격 포함 | 1300 / 2080 HWPUNIT |
| 내용 칸 높이 | 줄수×1300 + (줄수−1)×780 + 282 |
| 회색 제목 줄 / 절 제목 | 1582 / 약 2080 |
| 한 줄에 들어가는 폭 | 첫 줄 33.0, 다음 줄 31.3 (한글 1, 띄어쓰기 0.5) |
| 첫 본문 쪽 틀 / 다음 쪽 틀 높이 | 68862 / 71000 이하 |

- 한글 줄 나눔 기준은 문단 모양마다 다르고, 양식 본문은 대개 글자 단위라 낱말 중간("맞/춘")에서 끊긴다. 마지막 줄에 1~2글자만 남지 않게 문장 길이를 맞추고, 표 칸 글머리 목록은 어절 단위로 바꿀 수 있다(값은 `p2s-hangul-verify` "줄 나눔" 참고).
- 글머리(•, -, ♣) 다음 줄을 글머리 뒤에 맞추는 내어쓰기는 문단 모양의 `left=N`과 `intent=-N`을 함께 준다. `intent`만 음수로 주면 첫 줄이 칸 밖으로 나간다. `hp:case` 값의 2배를 `hp:default`에 넣는다.
- 양식 표가 '글자처럼 취급'(`treatAsChar="1"`)이면 내용이 늘 때 표가 통째로 다음 쪽으로 밀려, 앞 쪽이 비고 절 제목만 홀로 남는다. 내용을 채워 쪽이 늘 표는 글자처럼 취급을 끄고 `pageBreak="CELL"`로 쪽 경계에서 나눈다(`p2s-hangul-diagram` 함정 표 참고).
- 칸 높이(cellSz)는 최솟값이다. 내용을 줄이면 칸 높이도 다시 계산해 넣는다. 그대로 두면 빈칸이 남는다.
- 바깥 틀 표는 `pageBreak="NONE"`이라 넘쳐도 다음 쪽으로 이어지지 않는다. 쪽이 하나 늘거나 아래가 잘리므로 쪽수와 그림으로 확인한다.
- 고친 문단은 linesegarray를 지워야 한글이 다시 배치한다.

## 흔한 실수

| 실수 | 대처 |
|---|---|
| 작년 학교명·학급을 그대로 둠 | 1단계에서 올해 사실을 먼저 확인한다 |
| 표지 항목과 본문 번호가 어긋남 | 표지 목록을 기준으로 본문 소제목을 맞춘다 |
| 최종본에 파란 글자가 남음 | finalize_black 후 check_pdf에서 color 줄이 없어야 한다 |
| 쪽수만 맞추고 내용이 잘림 | 그림으로 마지막 줄과 아래 테두리를 확인한다 |
| 미리보기(PrvText) 내용이 예전 것 | 한글에서 한 번 저장하면 새로 생긴다고 안내한다 |
