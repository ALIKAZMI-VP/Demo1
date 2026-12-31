# Registers a salon and its owner login. The backend must be running.
$ErrorActionPreference = "Stop"
$api = "http://127.0.0.1:8000"

function Ask([string]$Label, [string]$Default = "") {
    $hint = if ($Default) { " [$Default]" } else { "" }
    do {
        $value = (Read-Host "$Label$hint").Trim()
        if (-not $value) { $value = $Default }
    } until ($value)
    return $value
}
function Read-Secret([string]$Label) {
    (New-Object System.Net.NetworkCredential("", (Read-Host $Label -AsSecureString))).Password
}

try { $null = Invoke-RestMethod "$api/health" -TimeoutSec 5 }
catch { throw "The backend is not running. Run 2-start.bat and wait for 'Application startup complete'." }

$regions = @{}
foreach ($item in (Invoke-RestMethod "$api/api/v1/public/regions" -TimeoutSec 10).countries) { $regions[$item.code] = $item }
Write-Host "Press Enter to accept the value in [brackets]."
$name = Ask "Salon name" "Demo Salon"
do { $slug = (Ask "Salon code (a-z, 0-9 and -)" "demo-salon").ToLower() } until ($slug -match "^[a-z0-9-]{2,100}$")
do { $country = (Ask "Country, as two letters such as PK, AE or GB" "PK").ToUpper() } until ($regions.ContainsKey($country))
$owner = Ask "Owner full name"
$email = Ask "Owner email"
while ($true) {
    $password = Read-Secret "New SalonSphere password (12 to 128 characters)"
    if ($password.Length -lt 12 -or $password.Length -gt 128) { Write-Host "It must be 12 to 128 characters." -ForegroundColor Yellow; continue }
    if ($password -cne (Read-Secret "Repeat the password")) { Write-Host "The passwords do not match." -ForegroundColor Yellow; continue }
    break
}

$json = @{
    name = $name; slug = $slug; country_code = $country
    currency_code = $regions[$country].currency; timezone_id = $regions[$country].timezone
    owner_email = $email; owner_name = $owner; owner_password = $password
} | ConvertTo-Json
try {
    $result = Invoke-RestMethod -Method Post -Uri "$api/api/v1/tenants" -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($json))
} catch {
    # Show only the reasons: validation replies can repeat the submitted values.
    $reason = $_.Exception.Message
    try {
        $detail = ($_.ErrorDetails.Message | ConvertFrom-Json).detail
        if ($detail -is [string]) { $reason = $detail }
        elseif ($detail) { $reason = ($detail | ForEach-Object { "$($_.loc[-1]): $($_.msg)" }) -join "; " }
    } catch { }
    throw "Could not create the salon. $reason"
}
Write-Host "Created '$($result.name)'." -ForegroundColor Green
if ($result.check_email) { Write-Host "First open the link we sent to $email." -ForegroundColor Yellow }
Write-Host "Sign in at http://localhost:5173 with salon code '$($result.slug)' and email '$email'."
