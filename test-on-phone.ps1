# Shows the software on a phone anywhere, through a temporary https address from Cloudflare.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Assert-Ok([string]$Message) {
    if ($LASTEXITCODE -ne 0) { throw $Message }
}
function Test-Port([int]$Port) {
    $client = New-Object Net.Sockets.TcpClient
    try { $client.Connect("127.0.0.1", $Port); return $true } catch { return $false } finally { $client.Close() }
}

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path ".env") -or -not (Test-Path $python)) { throw "Run 2-start.bat once first, and check that the software works on this computer." }
if (Test-Port 8000) { throw "Close the backend window (and the frontend window) first, then run this again." }
if (Test-Port 4173) { throw "Port 4173 is in use. Close the other test window first." }

$tunnelApp = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $tunnelApp) {
    $tunnelApp = @("${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe", "$env:ProgramFiles\cloudflared\cloudflared.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $tunnelApp) {
    throw "The free program cloudflared is missing. Open PowerShell, run:  winget install --id Cloudflare.cloudflared  then run this file again."
}

Write-Host "Preparing the pages..."
Set-Location frontend
npm.cmd install --no-fund --no-audit
Assert-Ok "npm install failed. See the error above."
npm.cmd run build:phone
Assert-Ok "Building the pages failed. See the error above."
Set-Location ..

$started = @()
$log = Join-Path ([IO.Path]::GetTempPath()) "salon-tunnel.log"
Remove-Item $log -ErrorAction SilentlyContinue
try {
    Write-Host "Asking Cloudflare for a temporary address..."
    $tunnel = Start-Process $tunnelApp -ArgumentList "tunnel", "--url", "http://127.0.0.1:4173" -RedirectStandardError $log -PassThru -NoNewWindow
    $started += $tunnel
    $address = $null
    foreach ($second in 1..40) {
        Start-Sleep -Seconds 1
        $match = Select-String -Path $log -Pattern "https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com" -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($match) { $address = $match.Matches[0].Value; break }
        if ($tunnel.HasExited) { break }
    }
    if (-not $address) { throw "Cloudflare gave no address. Check your internet connection. Details: $log" }

    # Only for this window. Your .env stays as it is.
    $env:PUBLIC_URL = $address
    $env:CORS_ORIGINS = $address
    $env:COOKIE_SECURE = "true"
    $env:API_DOCS = "false"

    $node = (Get-Command node).Source
    $started += Start-Process $node -ArgumentList "node_modules/vite/bin/vite.js", "preview" -WorkingDirectory (Join-Path $PSScriptRoot "frontend") -PassThru -NoNewWindow

    Set-Location backend
    & $python -m alembic upgrade head
    Assert-Ok "Could not update the database. Check that PostgreSQL is running."
    Write-Host ""
    Write-Host "Open this on your phone:  $address" -ForegroundColor Green
    Write-Host "Anyone who has this address can open the software. It stops working when you close this window." -ForegroundColor Yellow
    Write-Host ""
    & $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
}
finally {
    $started | Where-Object { $_ -and -not $_.HasExited } | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
}
