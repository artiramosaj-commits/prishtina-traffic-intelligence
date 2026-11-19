param(
    [string]$ContributorToken = 'test-contributor-token-0001',
    [double]$HeadingDeg = 180
)
$ErrorActionPreference = 'Stop'
# Improve Unicode display in Windows PowerShell 5.1 terminals.
try { chcp 65001 | Out-Null } catch {}
$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8
$OutputEncoding = $utf8
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectRoot
try {
    $port = 8080
    $apiKey = 'local-dev-api-key-change-this'
    foreach ($line in Get-Content '.env' -Encoding UTF8) {
        if ($line -match '^\s*API_HOST_PORT\s*=\s*(\d+)\s*$') { $port = [int]$Matches[1] }
        if ($line -match '^\s*API_KEY\s*=\s*(.*?)\s*$') { $apiKey = $Matches[1].Trim().Trim('"').Trim("'") }
    }
    $base = "http://127.0.0.1:$port"
    $headers = @{ 'X-API-Key' = $apiKey }
    Write-Host 'Checking API health...' -ForegroundColor Cyan
    Invoke-RestMethod -Uri "$base/health" -TimeoutSec 10 | ConvertTo-Json -Depth 5

    $probe = @{
        sample_id = [guid]::NewGuid().ToString()
        latitude = 42.662599
        longitude = 21.163441
        speed_kph = 12.3
        observed_at = [DateTimeOffset]::UtcNow.ToString('o')
        gps_accuracy_m = 20
        heading_deg = $HeadingDeg
    }
    $body = @{ probe = $probe } | ConvertTo-Json -Depth 6
    Write-Host 'Testing first-pass map matching near Mother Teresa Square...' -ForegroundColor Cyan
    Write-Warning "Heading $HeadingDeg degrees is a test fixture, not a measured phone compass heading. Treat direction assessment as diagnostic only."
    $result = Invoke-RestMethod -Method Post -Uri "$base/v1/map-match" -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $body -TimeoutSec 15
    $result | ConvertTo-Json -Depth 6
    if (-not $result.matched) {
        Write-Warning 'API is working, but this test coordinate did not produce a confident road match. This can be a coordinate/road-snapping issue, not an API failure.'
    }
} finally {
    Pop-Location
}
