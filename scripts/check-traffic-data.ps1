$ErrorActionPreference = 'Stop'
try { chcp 65001 | Out-Null } catch {}
$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8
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
    $headers = @{ 'X-API-Key' = $apiKey }
    $base = "http://127.0.0.1:$port"
    Write-Host '=== PLATFORM STATUS ===' -ForegroundColor Cyan
    $status = Invoke-RestMethod -Uri "$base/v1/diagnostics/status" -Headers $headers -TimeoutSec 15
    $status | ConvertTo-Json -Depth 6
    Write-Host '=== RECENT PRISHTINA TRAFFIC SNAPSHOTS ===' -ForegroundColor Cyan
    $traffic = Invoke-RestMethod -Uri "$base/v1/traffic/segments?west=21.08&south=42.58&east=21.27&north=42.74&limit=1000" -Headers $headers -TimeoutSec 15
    "features=$($traffic.count)"
    if ($traffic.count -gt 0) { $traffic.features | Select-Object -First 10 | ConvertTo-Json -Depth 8 }
    else { Write-Host 'No recent traffic snapshots exist. This is expected until genuine observations are stored and aggregated.' -ForegroundColor Yellow }
} finally {
    Pop-Location
}
