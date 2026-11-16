<#
업무용 한글 문서작업 — 새 컴퓨터(또는 새로 받은 폴더) 준비.

  pwsh -NoProfile -File setup.ps1            # 전체 준비
  pwsh -NoProfile -File setup.ps1 -SkipVenv  # 파이썬 환경은 건너뛰기

하는 일
  1. 작업/ .runtime/ 폴더 만들기(작업별 폴더는 시작.cmd 메뉴나 tools/new-job.ps1 로 만든다)
  2. .venv 만들고 requirements.txt 설치(lxml, pymupdf, pillow, pywin32, pyhwpx)
  3. 외부 hwpx 스킬(Canine89/hwpxskill, 고정 커밋)을 .claude/skills/hwpx 로 받기
  4. Codex 가 같은 스킬을 읽도록 .agents/skills/<이름> 정션 만들기(복사본 없음)
  5. 한글 COM 등록 여부와 보안 승인 모듈 상태 확인(바꾸지 않고 알리기만)
#>
param([switch]$SkipVenv)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Root = $PSScriptRoot
Set-Location -LiteralPath $Root
$HwpxRepo = 'https://github.com/Canine89/hwpxskill.git'
$HwpxCommit = 'cb5f25b6557b47b0339398d3b5d45a57bdcb4b28'

function Step($msg) { Write-Host "`n== $msg" -ForegroundColor Cyan }
function Ok($msg) { Write-Host "  OK  $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "  !!  $msg" -ForegroundColor Yellow }

Step '폴더'
foreach ($d in '작업', '.runtime') {
    New-Item -ItemType Directory -Force -Path (Join-Path $Root $d) | Out-Null
}
Ok '작업/ .runtime/'
foreach ($d in '원본', '결과', '참고') {
    if (Test-Path -LiteralPath (Join-Path $Root $d)) {
        Warn "예전 구조의 $d/ 가 맨 위에 남아 있음. 작업/NN_이름/ 안으로 옮긴다(README '쓰는 법')."
    }
}

if (-not $SkipVenv) {
    Step '파이썬 환경(.venv)'
    $venvPy = Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPy)) {
        $uv = Get-Command uv -ErrorAction SilentlyContinue
        if ($uv) {
            & uv venv (Join-Path $Root '.venv')
        } elseif (Get-Command py -ErrorAction SilentlyContinue) {
            & py -3 -m venv (Join-Path $Root '.venv')
        } else {
            & python -m venv (Join-Path $Root '.venv')
        }
    }
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        & uv pip install --python $venvPy -r (Join-Path $Root 'requirements.txt')
    } else {
        & $venvPy -m pip install -r (Join-Path $Root 'requirements.txt')
    }
    & $venvPy -c "import lxml, pymupdf, PIL, win32com.client, pyhwpx; print('import ok')"
    if ($LASTEXITCODE -ne 0) { throw '패키지 설치 확인 실패' }
    Ok $venvPy
}

Step '외부 hwpx 스킬'
$hwpxDir = Join-Path $Root '.claude\skills\hwpx'
if (Test-Path -LiteralPath (Join-Path $hwpxDir 'SKILL.md')) {
    Ok '이미 있음(그대로 둠)'
} elseif (Get-Command git -ErrorAction SilentlyContinue) {
    $tmp = Join-Path $Root '.runtime\hwpxskill-src'
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
    & git clone --quiet $HwpxRepo $tmp
    & git -C $tmp checkout --quiet $HwpxCommit
    if ($LASTEXITCODE -ne 0) { throw "hwpx 스킬 커밋 $HwpxCommit 을 받지 못함" }
    New-Item -ItemType Directory -Force -Path $hwpxDir | Out-Null
    Get-ChildItem -LiteralPath $tmp -Force | Where-Object { $_.Name -ne '.git' } |
        Copy-Item -Destination $hwpxDir -Recurse -Force
    Remove-Item -LiteralPath $tmp -Recurse -Force
    Ok "Canine89/hwpxskill @ $($HwpxCommit.Substring(0, 7))"
} else {
    Warn "git 이 없어 hwpx 스킬을 받지 못함. $HwpxRepo 의 $HwpxCommit 을 .claude\skills\hwpx 에 직접 넣는다."
}

Step 'Codex 스킬 연결(.agents/skills → .claude/skills 정션)'
$agentsDir = Join-Path $Root '.agents\skills'
New-Item -ItemType Directory -Force -Path $agentsDir | Out-Null
Get-ChildItem -LiteralPath (Join-Path $Root '.claude\skills') -Directory | ForEach-Object {
    $link = Join-Path $agentsDir $_.Name
    if (-not (Test-Path -LiteralPath $link)) {
        New-Item -ItemType Junction -Path $link -Target $_.FullName | Out-Null
    }
    Ok $_.Name
}

Step '한글 COM 상태(확인만)'
if (Test-Path -LiteralPath 'Registry::HKEY_CLASSES_ROOT\HWPFrame.HwpObject') {
    Ok '한글 자동화 객체 HWPFrame.HwpObject 등록됨'
} else {
    Warn '한글 자동화 객체가 없음: 한글이 설치되지 않았으면 한글 열기 검증은 사용자가 직접 한다.'
}
$mod = Get-ItemProperty -Path 'HKCU:\Software\HNC\HwpAutomation\Modules' -Name 'FilePathCheckerModule' -ErrorAction SilentlyContinue
if ($mod) {
    Warn '보안 승인 모듈이 등록된 채 남아 있음. 진행 중인 한글 작업이 없으면 지운다:'
    Write-Host "      Remove-ItemProperty -Path 'HKCU:\Software\HNC\HwpAutomation\Modules' -Name 'FilePathCheckerModule'"
} else {
    Ok '보안 승인 모듈 미등록(평소 정상 상태)'
}

Step '끝'
Write-Host '  시작.cmd 를 더블클릭하면 작업 목록이 나온다. 새 작업은 N.'
