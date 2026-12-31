# Creates .env, then the PostgreSQL user and database named in it.
# Safe to run again: it changes nothing if the connection already works.
param([string]$PsqlPath = "", [string]$AdminUser = "postgres")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Find-Psql {
    $command = Get-Command psql -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) { return $command.Source }
    $found = @()
    foreach ($item in (Get-ItemProperty "HKLM:\SOFTWARE\PostgreSQL\Installations\*" -ErrorAction SilentlyContinue)) {
        $found += Get-Item (Join-Path $item."Base Directory" "bin\psql.exe") -ErrorAction SilentlyContinue
    }
    foreach ($drive in (Get-PSDrive -PSProvider FileSystem)) {
        $found += Get-Item (Join-Path $drive.Root "Program Files\PostgreSQL\*\bin\psql.exe") -ErrorAction SilentlyContinue
    }
    $found | Where-Object { $_ } | Select-Object -First 1 -ExpandProperty FullName
}

# Runs one SQL command. Sets $script:sqlOk, returns the output.
function Invoke-Sql([string]$User, [string]$Password, [string]$Database, [string]$Sql) {
    $env:PGPASSWORD = $Password
    $ErrorActionPreference = "Continue"
    try {
        $output = & $PsqlPath -w -X -q -t -A -v ON_ERROR_STOP=1 -U $User -h $dbHost -p $dbPort -d $Database -c $Sql
        $script:sqlOk = ($LASTEXITCODE -eq 0)
        return $output
    } finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
}

if (-not (Test-Path ".env")) {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $secret = ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
    (Get-Content ".env.example") -replace "^JWT_SECRET=.*", "JWT_SECRET=$secret" | Set-Content ".env" -Encoding ASCII
    Write-Host "Created .env"
}

$line = Get-Content ".env" | Where-Object { $_ -match "^\s*DATABASE_URL\s*=" } | Select-Object -Last 1
if ($line -notmatch "=\s*[`"']?postgresql\+psycopg://([^:]+):([^@]+)@([^:/]+)(?::(\d+))?/([A-Za-z0-9_]+)") {
    throw "DATABASE_URL in .env is missing or is not a PostgreSQL address. See .env.example."
}
$appUser = $Matches[1]
$appPassword = [Uri]::UnescapeDataString($Matches[2])
$dbHost = $Matches[3]
$dbPort = if ($Matches[4]) { $Matches[4] } else { "5432" }
$dbName = $Matches[5]
if ($appUser -cnotmatch "^[a-z_][a-z0-9_]*$" -or $dbName -cnotmatch "^[a-z_][a-z0-9_]*$") {
    throw "Use only lowercase letters, digits and _ for the user and database names in DATABASE_URL."
}

if (-not $PsqlPath) { $PsqlPath = Find-Psql }
if (-not $PsqlPath) {
    throw "psql.exe was not found. Install PostgreSQL, or run: .\setup-database.ps1 -PsqlPath 'X:\path\to\psql.exe'"
}
Write-Host "Using $PsqlPath"

Write-Host "Checking whether the app can already connect (an error here is normal the first time)..."
$null = Invoke-Sql $appUser $appPassword $dbName "SELECT 1"
if ($sqlOk) {
    Write-Host "The database is already set up." -ForegroundColor Green
    return
}

$connected = $false
for ($try = 1; $try -le 3 -and -not $connected; $try++) {
    $secure = Read-Host "Enter the password of the PostgreSQL admin user '$AdminUser'" -AsSecureString
    $adminPassword = (New-Object System.Net.NetworkCredential("", $secure)).Password
    $null = Invoke-Sql $AdminUser $adminPassword "postgres" "SELECT 1"
    $connected = $sqlOk
}
if (-not $connected) { throw "Could not log in to PostgreSQL. Check the error above: wrong password, or PostgreSQL is not running on port $dbPort." }

$sqlPassword = $appPassword.Replace("'", "''")
$roleExists = Invoke-Sql $AdminUser $adminPassword "postgres" "SELECT 1 FROM pg_roles WHERE rolname = '$appUser'"
if (-not $roleExists) {
    $null = Invoke-Sql $AdminUser $adminPassword "postgres" "CREATE ROLE $appUser WITH LOGIN PASSWORD '$sqlPassword'"
    if (-not $sqlOk) { throw "Could not create the user '$appUser'." }
    Write-Host "Created user $appUser"
}

$dbExists = Invoke-Sql $AdminUser $adminPassword "postgres" "SELECT 1 FROM pg_database WHERE datname = '$dbName'"
if (-not $dbExists) {
    $null = Invoke-Sql $AdminUser $adminPassword "postgres" "CREATE DATABASE $dbName OWNER $appUser"
    if (-not $sqlOk) { throw "Could not create the database '$dbName'." }
    Write-Host "Created database $dbName"
}

$null = Invoke-Sql $appUser $appPassword $dbName "SELECT 1"
if (-not $sqlOk -and $roleExists) {
    Write-Host "The user '$appUser' already exists with a different password." -ForegroundColor Yellow
    $answer = Read-Host "Change its password to the one in .env? Other copies of the app will need the same password. (y/n)"
    if ($answer -ne "y") { throw "Stopped. Put the user's existing password in DATABASE_URL in .env, then run this again." }
    $null = Invoke-Sql $AdminUser $adminPassword "postgres" "ALTER ROLE $appUser WITH LOGIN PASSWORD '$sqlPassword'"
    $null = Invoke-Sql $appUser $appPassword $dbName "SELECT 1"
}
if (-not $sqlOk) { throw "The app user still cannot connect. See the error above." }
Write-Host "Database ready. Next: run 2-start.bat" -ForegroundColor Green
