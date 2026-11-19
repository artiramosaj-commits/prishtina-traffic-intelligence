$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectRoot
try {
    $port = 8091
    if (Test-Path '.env') {
        foreach ($line in (Get-Content '.env' -Encoding UTF8)) {
            if ($line -match '^\s*API_LAN_HOST_PORT\s*=\s*(\d+)\s*$') { $port = [int]$Matches[1] }
        }
    }
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 5
    $health | ConvertTo-Json -Depth 4
    if ($health.status -ne 'ok' -or $health.database -ne 'connected') { throw 'Mobile API is responding but database is unavailable.' }
} finally {
    Pop-Location
}
