# One-time backend setup. Run from anywhere:  .\scripts\setup-backend.ps1
# (If PowerShell blocks scripts:  Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass )
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location "$root\backend"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Python was not found. Install Python 3.12 from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'." }
python --version

if (-not (Test-Path ".venv")) { python -m venv .venv }
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

# Creates backend\.env with random JWT_SECRET and SETUP_TOKEN (never overwrites an existing .env)
& ".\.venv\Scripts\python.exe" scripts\generate_env.py

Write-Host ""
Write-Host "Make sure MongoDB is running (Windows service 'MongoDB'), then:" -ForegroundColor Cyan
Write-Host "  .\.venv\Scripts\python.exe scripts\init_db.py"
Write-Host "  .\scripts\run-backend.ps1"
