# One-time setup: creates a virtual environment and installs the libraries.
# Run from this folder in PowerShell:   .\setup.ps1
$ErrorActionPreference = "Stop"

Write-Host "Creating virtual environment in .venv ..."
py -3 -m venv .venv

Write-Host "Installing libraries (needs internet this one time) ..."
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host ""
Write-Host "Done! Start the app with:  .\run.ps1"
