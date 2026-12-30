@echo off
cd /d "%~dp0" || exit /b 1
where py >nul 2>nul
if errorlevel 1 (
  python scripts\verification\run_tests.py %*
) else (
  py -3 scripts\verification\run_tests.py %*
)
set "result=%errorlevel%"
pause
exit /b %result%
