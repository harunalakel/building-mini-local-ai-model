# Starts the chat app. Run from this folder in PowerShell:   .\run.ps1
# Your browser opens at http://localhost:8501  (press Ctrl+C here to stop)

# Stop copies of the app still running from earlier (Python programs on 8501-8505).
Get-NetTCPConnection -State Listen -LocalPort 8501,8502,8503,8504,8505 -ErrorAction SilentlyContinue |
    ForEach-Object { Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue } |
    Where-Object { $_.ProcessName -like 'python*' } |
    Stop-Process -Force -ErrorAction SilentlyContinue

.\.venv\Scripts\python.exe -m streamlit run app.py
