@echo off
REM Run jobfleet from this repo, whatever the PATH or venv situation.
REM See ./jf for the reasoning. Usage:  jf agent status
setlocal
set "HERE=%~dp0"
set "PYTHONPATH=%HERE%;%PYTHONPATH%"

if exist "%HERE%.venv\Scripts\python.exe" (
  "%HERE%.venv\Scripts\python.exe" -m jobfleet.cli %*
  exit /b %errorlevel%
)

where python >nul 2>nul
if %errorlevel%==0 (
  python -m jobfleet.cli %*
  exit /b %errorlevel%
)

echo No Python found. Install Python 3.10+, then run: powershell -File install.ps1 1>&2
exit /b 1
