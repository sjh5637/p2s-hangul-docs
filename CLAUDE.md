@AGENTS.md

## Claude Code 전용

- 이 폴더에서 Claude를 열려면 `시작.cmd`를 더블클릭한다. 작업 목록이 나오고, 고른 작업 폴더가 첫 메시지로 전달된다(`tools/start.ps1`). 상위 폴더에서 시작하면 이 폴더 파일을 다룰 때 스킬이 늦게 잡힌다. Claude 앱이나 VS Code에서는 이 폴더 맨 위를 열고, Claude 앱의 작업트리(worktree)는 끈 채로 쓴다(README "Claude 앱·VS Code에서 쓰기").
- “AI 티 없애줘”, “자연스럽게 다듬어줘” 같은 윤문 요청에는 `humanize-korean` 스킬을 쓴다. 맞춤법·오탈자만 고치는 요청은 스킬 없이 직접 고친다.
- 글쓰기 요청에는 brainstorming·writing-plans 같은 개발용 절차 스킬을 쓰지 않는다. 위 “작업 방식”을 따른다.
- 이 폴더의 `.claude/settings.json`은 caveman 플러그인을 끈다. 결과 글에 압축 말투가 들어가지 않게 하기 위해서다.
