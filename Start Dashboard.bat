@echo off
cd /d "%~dp0" || exit /b 1
if not exist ".web-env\Scripts\python.exe" (
  echo Complete First launch in backend\tracking_service\README.md to create .web-env.
  pause
  exit /b 1
)
".web-env\Scripts\python.exe" -m backend.tracking_service --trusted-lan
if errorlevel 1 pause
