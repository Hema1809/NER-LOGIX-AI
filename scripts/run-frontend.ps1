# TERMINAL 2 - starts the web app on http://localhost:5173
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location "$root\frontend"
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Node.js was not found. Install the LTS version (20 or 22) from https://nodejs.org/" }
node --version
if (-not (Test-Path "node_modules")) { npm install }
npm run dev
