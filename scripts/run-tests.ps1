# Runs the backend tests and the frontend syntax check. Prints real results - read them.
$root = Split-Path -Parent $PSScriptRoot
Set-Location "$root\backend"
$py = if (Test-Path ".venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
& $py -m pytest -q
$backendExit = $LASTEXITCODE
Set-Location "$root\frontend"
if (Test-Path "node_modules") { npm run check; $frontExit = $LASTEXITCODE } else { Write-Host "frontend: run 'npm install' first to enable 'npm run check'." -ForegroundColor Yellow; $frontExit = 0 }
if ($backendExit -ne 0 -or $frontExit -ne 0) { Write-Host "SOME CHECKS FAILED" -ForegroundColor Red; exit 1 } else { Write-Host "All executed checks passed." -ForegroundColor Green }
