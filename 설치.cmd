@echo off
rem Double-click to prepare this folder (python .venv, MCP server, skills). Runs setup.ps1.
rem Uses PowerShell 7 (pwsh) if present, otherwise Windows PowerShell 5.1. ExecutionPolicy Bypass for this run only.
cd /d "%~dp0"
where pwsh >nul 2>nul
if %errorlevel%==0 (
  pwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
)
echo.
pause
