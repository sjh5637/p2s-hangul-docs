<#
시작 메뉴: 작업을 골라 그 작업 폴더를 기준으로 Claude Code 를 연다. 시작.cmd 가 부른다.

  번호   그 작업으로 열기
  N      새 작업 만들기(한글 자판 상태의 ㅜ 도 받는다)
  Enter  작업을 고르지 않고 열기

시험용: -Choice 로 메뉴 입력을, -Name 으로 새 작업 이름을 미리 주고,
-DryRun 이면 Claude 를 열지 않고 넘길 첫 메시지만 출력한다.
#>
param([string]$Choice, [string]$Name, [switch]$DryRun)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$jobsDir = Join-Path $Root '작업'
$scripted = $PSBoundParameters.ContainsKey('Choice')

$jobs = @()
if (Test-Path -LiteralPath $jobsDir) {
    $jobs = @(Get-ChildItem -LiteralPath $jobsDir -Directory | Sort-Object Name)
}

Write-Host ''
Write-Host '  업무용 한글 문서작업' -ForegroundColor Cyan
Write-Host ''
if ($jobs.Count -eq 0) { Write-Host '  (아직 작업이 없음)' }
for ($i = 0; $i -lt $jobs.Count; $i++) {
    Write-Host ('  {0,2})  {1}' -f ($i + 1), $jobs[$i].Name)
}
Write-Host '   N)  새 작업 만들기'
Write-Host '  Enter)  작업을 고르지 않고 열기'
Write-Host ''

$job = $null
$isNew = $false
while ($true) {
    $in = if ($scripted) { $Choice } else { Read-Host '  고르세요' }
    $in = "$in".Trim()
    if ($in -eq '') { break }
    if ($in -in 'N', 'n', 'ㅜ') {
        $n = if ($Name) { $Name } else { Read-Host '  새 작업 이름' }
        try {
            $job = Get-Item -LiteralPath (& (Join-Path $PSScriptRoot 'new-job.ps1') -Name "$n" -Root $Root)
            $isNew = $true
            break
        } catch {
            Write-Host "  $($_.Exception.Message)" -ForegroundColor Yellow
            if ($scripted) { exit 2 }
            continue
        }
    }
    if ($in -match '^\d+$' -and [int]$in -ge 1 -and [int]$in -le $jobs.Count) {
        $job = $jobs[[int]$in - 1]
        break
    }
    Write-Host '  목록의 번호, N, Enter 중에서 고르세요.' -ForegroundColor Yellow
    if ($scripted) { exit 2 }
}

$msg = $null
if ($job) {
    $rel = "작업/$($job.Name)/"
    $rule = "AGENTS.md의 '작업 폴더' 규칙대로 원본·결과·참고는 이 폴더 안의 것을 쓴다. HANDOFF.md는 키트 맨 위의 것을 쓴다."
    if ($isNew) {
        $msg = "이번 작업 폴더는 $rel 이다(방금 새로 만듦). $rule 어떤 작업을 할지 물어봐 줘."
    } else {
        $msg = "이번 작업 폴더는 $rel 이다. $rule 키트 맨 위 HANDOFF.md가 있으면 읽고 지금 상태를 짧게 알려 줘. 아직 아무것도 고치지 마."
    }
    try { $Host.UI.RawUI.WindowTitle = "한글 문서작업 - $($job.Name)" } catch {}
}

if ($DryRun) {
    if ($msg) { Write-Output $msg } else { Write-Output '(첫 메시지 없음)' }
    return
}

if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
    Write-Host '  claude 명령을 찾지 못함. Claude Code 설치를 확인하세요.' -ForegroundColor Yellow
    Read-Host '  Enter 를 누르면 닫힘' | Out-Null
    exit 1
}
if ($msg) { & claude $msg } else { & claude }
