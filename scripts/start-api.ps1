$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectRoot
try {
    if (-not (Test-Path '.env')) {
        Copy-Item '.env.example' '.env'
        Write-Host 'Created .env with local development settings.' -ForegroundColor Yellow
    }
    Write-Host 'Applying additive GPS ingestion database migration...' -ForegroundColor Cyan
    & "$PSScriptRoot\apply-gps-migration.ps1"
    if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }

    Write-Host 'Building and starting the local API...' -ForegroundColor Cyan
    docker compose up -d --build api
    if ($LASTEXITCODE -ne 0) { throw 'Could not build/start API service.' }

    $port = 8080
    foreach ($line in Get-Content '.env') {
        if ($line -match '^\s*API_HOST_PORT\s*=\s*(\d+)\s*$') { $port = [int]$Matches[1] }
    }
    $healthUrl = "http://127.0.0.1:$port/health"
    $healthy = $false
    for ($attempt = 1; $attempt -le 20; $attempt++) {
        try {
            $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 3
            if ($health.status -eq 'ok') { $healthy = $true; break }
        } catch {
            Start-Sleep -Seconds 2
        }
    }
    if (-not $healthy) {
        docker compose logs --tail 80 api
        throw "API did not become healthy at $healthUrl. Inspect logs above."
    }
    Write-Host "API is ready: $healthUrl" -ForegroundColor Green
    Write-Host "API documentation: http://127.0.0.1:$port/docs" -ForegroundColor Green
} finally {
    Pop-Location
}
