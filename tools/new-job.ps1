<#
새 작업 폴더 만들기: 작업/NN_이름/ 아래에 원본/ 결과/ 참고/ 를 만든다.

  pwsh -NoProfile -File tools/new-job.ps1 -Name "학교폭력 예방 계획서"

번호(NN)는 이미 있는 작업 폴더의 가장 큰 번호에 1을 더한다.
만든 폴더의 전체 경로를 한 줄로 출력한다.
#>
param(
    [Parameter(Mandatory)][string]$Name,
    [string]$Root = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# 폴더 이름에 쓸 수 없는 글자를 빼고 공백을 정리한다.
$clean = ($Name -replace '[\\/:*?"<>|]', '' -replace '\s+', ' ').Trim().TrimEnd('.')
if (-not $clean) { throw "작업 이름으로 쓸 글자가 없음: '$Name'" }

$jobsDir = Join-Path $Root '작업'
New-Item -ItemType Directory -Force -Path $jobsDir | Out-Null

$max = 0
Get-ChildItem -LiteralPath $jobsDir -Directory | ForEach-Object {
    if ($_.Name -match '^(\d+)_') { $max = [Math]::Max($max, [int]$Matches[1]) }
}
$jobDir = Join-Path $jobsDir ('{0:D2}_{1}' -f ($max + 1), $clean)

foreach ($d in '원본', '결과', '참고') {
    New-Item -ItemType Directory -Force -Path (Join-Path $jobDir $d) | Out-Null
}
Write-Output $jobDir
