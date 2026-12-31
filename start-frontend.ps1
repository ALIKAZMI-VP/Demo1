$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "frontend")

if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw "Node.js was not found. Install the LTS version from nodejs.org." }
npm.cmd install --no-fund --no-audit
if ($LASTEXITCODE -ne 0) { throw "npm install failed. See the error above." }
Write-Host "Starting frontend. Keep this window open, then go to http://localhost:5173" -ForegroundColor Green
npm.cmd run dev
