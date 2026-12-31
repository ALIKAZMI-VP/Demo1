$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Assert-Ok([string]$Message) {
    if ($LASTEXITCODE -ne 0) { throw $Message }
}

if (-not (Test-Path ".env")) { throw "No .env file. Run 1-setup.bat first." }

# Older .env files have no JWT_SECRET, or still have the public example value.
$envPath = Join-Path $PSScriptRoot ".env"
$lines = @(Get-Content $envPath -Encoding UTF8)
$secretLine = $lines | Where-Object { $_ -match "^\s*JWT_SECRET\s*=" } | Select-Object -Last 1
if (-not $secretLine -or $secretLine -match "=\s*[`"']?(change-this-in-production)?[`"']?\s*$") {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $lines = @($lines | Where-Object { $_ -notmatch "^\s*JWT_SECRET\s*=" }) + ("JWT_SECRET=" + (($bytes | ForEach-Object { $_.ToString("x2") }) -join ""))
    [IO.File]::WriteAllLines($envPath, [string[]]$lines)
    Write-Host "Added a private JWT_SECRET to .env"
}

$client = New-Object Net.Sockets.TcpClient
try { $client.Connect("127.0.0.1", 8000); $inUse = $true } catch { $inUse = $false } finally { $client.Close() }
if ($inUse) { throw "Port 8000 is already in use. Close the other backend window, then try again." }

$python = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Python was not found. Install Python 3.14 and tick 'Add python.exe to PATH'." }
    python -c "import sys; sys.exit(not ((3, 11) <= sys.version_info[:2] <= (3, 14)))"
    Assert-Ok "This project needs Python 3.11, 3.12, 3.13 or 3.14."
    python -m venv .venv
    Assert-Ok "Could not create the Python environment."
}

Write-Host "Installing backend packages..."
& $python -m pip install -q --disable-pip-version-check -r backend/requirements.txt
Assert-Ok "Package installation failed. Check your internet connection and the error above."

$python = (Resolve-Path $python).Path
Set-Location backend
Write-Host "Updating database tables..."
& $python -m alembic upgrade head
Assert-Ok "Could not update the database. Check that PostgreSQL is running, then run 1-setup.bat."

Write-Host "Starting backend. Keep this window open." -ForegroundColor Green
& $python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
