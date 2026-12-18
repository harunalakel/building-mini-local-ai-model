@echo off
REM Starts the chat app. Just double-click this file.
REM Your browser opens at http://localhost:8501. Close this window to stop.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo The setup has not been run yet. Double-click setup.bat first.
    pause
    exit /b 1
)

REM Stop copies of the app that are still running from earlier (they would
REM keep ports 8501, 8502 ... busy). Only Python programs on those ports are stopped.
echo Stopping old copies of the app (if any) ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -State Listen -LocalPort 8501,8502,8503,8504,8505 -ErrorAction SilentlyContinue | ForEach-Object { Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue } | Where-Object { $_.ProcessName -like 'python*' } | Stop-Process -Force -ErrorAction SilentlyContinue"

".venv\Scripts\python.exe" -m streamlit run app.py
pause
