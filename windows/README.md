## Windows 프로젝트 설치

Git for Windows와 uv가 필요합니다. 빈 프로젝트 폴더에서 시작하세요. 아래 명령은 이 릴리스의 설치 프로그램을 임시 폴더에 내려받고 SHA256을 확인한 뒤 실행합니다. 제품 ZIP은 공식 GitHub의 최신 일반 릴리스에서 받아 GitHub가 제공하는 SHA256과 대조합니다.

```powershell
$ErrorActionPreference = 'Stop'
$scriptFile = Join-Path ([IO.Path]::GetTempPath()) ("p2s-" + [guid]::NewGuid() + ".py")
Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/sjh5637/p2s-hangul-docs/releases/download/v0.2.1/install.py' -OutFile $scriptFile
if ((Get-FileHash -LiteralPath $scriptFile -Algorithm SHA256).Hash -ne '932BE709DC1C2744BC6342654E964F1157CFF866FB8C8D3DE28DBA772A01CBCA') { throw 'SHA256 mismatch' }
uv --no-config run --no-project --python 3.11 python -I -B -X utf8 $scriptFile --project "$((Get-Location).Path)" --product hangul
```

- 두 제품 모두 설치하려면 마지막 옵션을 `--product both`로 지정합니다. 개별 선택은 `hangul` 또는 `coordinator`입니다.
- Windows 64비트와 인터넷 연결이 필요합니다. 한글 문서의 실제 열림 및 PDF 변환은 한컴 한글이 설치된 환경에서 확인합니다. 외부 hwpx 스킬은 Canine89/hwpxskill의 고정 커밋을 사용합니다.
- 실행 환경은 상위 P2S-Tools 아래 프로젝트별로 생성합니다. uv의 Python과 다운로드 캐시는 공유될 수 있습니다. Codex, Claude Code, OpenCode의 프로젝트 설정에만 서버를 추가합니다. 협업을 선택하면 일반 Git 저장소와 로컬 별칭을 사용합니다. 최초 연결 시 앱에서 승인하세요.
- MCP 시작 시 GitHub의 새 버전을 확인하고 성공한 조회는 하루 동안 저장합니다. 비활성화하려면 P2S_NO_UPDATE_CHECK=1을 설정하세요. 설치 명령에 --check를 추가하면 최신 버전만 조회합니다. 업데이트는 작업을 종료하고 최신 설치 명령을 다시 실행합니다.
- 기존 설정과 작업은 먼저 백업하세요. 과거의 소스 체크아웃, 수동 설치, 이전 별칭 및 로컬 전용 버전은 새 빈 프로젝트에서 먼저 검증하세요. 변경된 파일이나 충돌이 있으면 강제로 덮어쓰지 마세요. 설치 실패 시 일부 준비 파일이 남을 수 있습니다.
- 설치 후 세 앱의 명령 구성을 비교하고 실제 MCP의 도구 목록을 확인합니다. 한글은 guide도 호출합니다. 에이전트의 승인과 한컴 문서 검사는 별도입니다.
- 설치용 소스는 이 태그의 windows/ 아래에 있습니다. 기존 저장소 루트의 설치 방식과 혼용하지 마세요.

English: Run the PowerShell block from an empty Windows project with Git and uv. Choose both, hangul or coordinator. Restart your client and approve the project MCPs. Re-run the latest installer to update.