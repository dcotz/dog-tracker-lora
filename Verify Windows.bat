@echo off
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" scripts\verification\verify.py windows
) else (
  py -3.12 scripts\verification\verify.py windows
)
set "result=%errorlevel%"
pause
exit /b %result%
