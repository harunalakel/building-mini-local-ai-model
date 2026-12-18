@echo off
REM One-time setup. Just double-click this file.
REM It creates a virtual environment (.venv) and installs the libraries.
cd /d "%~dp0"

echo Creating virtual environment in .venv ...
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m venv .venv
) else (
    python -m venv .venv
)

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo ERROR: Could not create the virtual environment.
    echo Python is probably not installed. Install Python 3.11 or newer from
    echo https://www.python.org/downloads/  and tick "Add python.exe to PATH".
    echo.
    pause
    exit /b 1
)

echo Installing libraries (needs internet this one time) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo.
    echo ERROR: Installing the libraries failed. See the messages above.
    pause
    exit /b 1
)

echo.
echo Done! Now double-click run.bat to start the app.
pause
