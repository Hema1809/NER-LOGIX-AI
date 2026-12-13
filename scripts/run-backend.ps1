# TERMINAL 1 - starts the API on http://localhost:8000  (docs: http://localhost:8000/docs)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location "$root\backend"
if (-not (Test-Path ".venv\Scripts\python.exe")) { throw "Run .\scripts\setup-backend.ps1 first." }
if (-not (Test-Path ".env")) { throw "backend\.env is missing. Run .\scripts\setup-backend.ps1 first." }
& ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
