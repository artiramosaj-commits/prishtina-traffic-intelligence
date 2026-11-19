param(
    [double]$Latitude = 42.662599,
    [double]$Longitude = 21.163441,
    [double]$HeadingDeg = 133.2,
    [double]$SpeedKph = 12.3,
    [double]$GpsAccuracyM = 20
)
$ErrorActionPreference = 'Stop'
try { chcp 65001 | Out-Null } catch {}
$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8
$OutputEncoding = $utf8
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectRoot
try {
    if (-not (Test-Path '.env')) { throw '.env is missing. Run .\scripts\start-api.ps1 first.' }
    $port = 8080
    $apiKey = 'local-dev-api-key-change-this'
    foreach ($line in Get-Content '.env' -Encoding UTF8) {
        if ($line -match '^\s*API_HOST_PORT\s*=\s*(\d+)\s*$') { $port = [int]$Matches[1] }
        if ($line -match '^\s*API_KEY\s*=\s*(.*?)\s*$') { $apiKey = $Matches[1].Trim().Trim('"').Trim("'") }
    }
    $base = "http://127.0.0.1:$port"
    $headers = @{
        'X-API-Key' = $apiKey
        'X-Contributor-Token' = ('dryrun-contributor-' + [guid]::NewGuid().ToString('N'))
    }
    $probe = @{
        sample_id = [guid]::NewGuid().ToString()
        latitude = $Latitude
        longitude = $Longitude
        speed_kph = $SpeedKph
        observed_at = [DateTimeOffset]::UtcNow.ToString('o')
        gps_accuracy_m = $GpsAccuracyM
        heading_deg = $HeadingDeg
    }
    $payload = @{
        trip_token = ('dryrun-trip-' + [guid]::NewGuid().ToString('N'))
        dry_run = $true
        samples = @($probe)
    } | ConvertTo-Json -Depth 8

    Write-Host 'Running observation ingestion in DRY-RUN mode.' -ForegroundColor Cyan
    Write-Warning 'The heading is a test value, not live phone GPS. All INSERT statements will be rolled back; no traffic data will be retained.'
    $result = Invoke-RestMethod -Method Post -Uri "$base/v1/observations/batch" -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $payload -TimeoutSec 30
    $result | ConvertTo-Json -Depth 8

    if (-not $result.dry_run -or $result.persisted -or $result.counts.stored -ne 0) {
        throw 'Safety check failed: the API did not confirm a non-persisting dry run.'
    }
    if ($result.counts.would_store -ne 1) {
        throw 'The sample was not matched and validated for insertion. Inspect the results above; no test observation was persisted.'
    }
    Write-Host 'PASS: database matching and INSERT constraints succeeded; transaction was rolled back.' -ForegroundColor Green
} finally {
    Pop-Location
}
