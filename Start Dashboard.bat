@echo off
cd /d "%~dp0" || exit /b 1
if defined VIRTUAL_ENV (
  if exist "%VIRTUAL_ENV%\Scripts\python.exe" (
    "%VIRTUAL_ENV%\Scripts\python.exe" -m backend.tracking_service --trusted-lan
    if errorlevel 1 pause
    exit /b 0
  )
)

set "PYTHON="
for %%P in ("venv\Scripts\python.exe" ".venv\Scripts\python.exe" "env\Scripts\python.exe" ".env\Scripts\python.exe" ".dev-env\Scripts\python.exe") do (
  if exist %%~P set "PYTHON=%%~P"
)
if defined PYTHON (
  "%PYTHON%" -m backend.tracking_service --trusted-lan
  if errorlevel 1 pause
  exit /b 0
)

where py >nul 2>&1
if not errorlevel 1 (
  py -3.12 -m backend.tracking_service --trusted-lan
  if errorlevel 1 pause
  exit /b 0
)

echo Complete First launch in backend\tracking_service\README.md to create a Python virtual environment.
  pause
  exit /b 1
