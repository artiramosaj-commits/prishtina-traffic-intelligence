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
    $result = Invoke-RestMethod -Uri "http://127.0.0.1:$port/v1/diagnostics/status" -Headers $headers -TimeoutSec 15
    $result | ConvertTo-Json -Depth 6
} finally {
    Pop-Location
}
