$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\database-functions.ps1"
Push-Location $ProjectRoot
try {
    if (-not (Test-Path '.env')) {
        Copy-Item '.env.example' '.env'
        Write-Host 'Created .env with local development settings.' -ForegroundColor Yellow
    }
    docker compose up -d postgis
    if ($LASTEXITCODE -ne 0) { throw 'Could not start PostGIS.' }
    $db = Get-ProjectDatabaseSettings -ProjectRoot $ProjectRoot
    $ready = $false
    for ($attempt = 1; $attempt -le 30; $attempt++) {
        docker compose exec -T postgis pg_isready -U $db.User -d $db.Database *> $null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 2
    }
    if (-not $ready) { throw 'PostGIS did not become ready. Inspect: docker compose logs --tail 80 postgis' }

    $trafficTable = & docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -At -U $db.User -d $db.Database -c "SELECT CASE WHEN to_regclass('public.traffic_observations') IS NOT NULL AND to_regclass('public.road_segments') IS NOT NULL THEN 'present' ELSE 'missing' END;"
    if ($LASTEXITCODE -ne 0 -or (($trafficTable | Out-String).Trim() -notmatch 'present')) {
        throw 'The Prishtina road graph/traffic schema is missing. Complete the v0.3.3 road graph build before applying this migration.'
    }

    Write-Host 'Applying additive GPS ingestion migration. Existing road and observation data is preserved.' -ForegroundColor Cyan
    $exitCode = Invoke-ProjectPsql -DatabaseSettings $db -PsqlArguments @('-f', '/sql/04_gps_ingestion.sql')
    if ($exitCode -ne 0) { throw 'GPS ingestion migration failed. Review the SQL error; do not reset the database.' }
    Write-Host 'GPS ingestion migration applied successfully.' -ForegroundColor Green
} finally {
    Pop-Location
}
