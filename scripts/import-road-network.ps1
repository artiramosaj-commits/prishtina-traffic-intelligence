param(
    [switch]$ForceDownload,
    [switch]$ForceSourceImport
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\database-functions.ps1"
Push-Location $ProjectRoot
try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Docker CLI not found. Install Docker Desktop and reopen PowerShell.'
    }
    docker info *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Docker Desktop is installed but the Docker engine is not running.' }

    if (-not (Test-Path '.env')) {
        Copy-Item '.env.example' '.env'
        Write-Host 'Created .env with local development credentials. Do not expose these credentials publicly.' -ForegroundColor Yellow
    }
    $db = Get-ProjectDatabaseSettings -ProjectRoot $ProjectRoot

    Write-Host "Using database '$($db.Database)' as '$($db.User)'." -ForegroundColor DarkGray
    Write-Host 'Starting PostGIS...' -ForegroundColor Cyan
    docker compose up -d postgis
    if ($LASTEXITCODE -ne 0) { throw 'Could not start PostGIS.' }

    if ($ForceDownload) {
        & "$PSScriptRoot\download-kosovo-osm.ps1" -ForceDownload
        if (-not $?) { throw 'OSM download failed.' }
    }

    $sourceQuery = "SELECT CASE WHEN to_regclass('public.road_ways') IS NOT NULL AND to_regclass('public.traffic_control_nodes') IS NOT NULL THEN 'present' ELSE 'missing' END;"
    # Capture this one-line result directly; no intermediate POSIX shell is used.
    $sourceStatus = & docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -At -U $db.User -d $db.Database -c $sourceQuery
    $sourceExitCode = $LASTEXITCODE
    if ($sourceExitCode -ne 0) { throw 'Could not inspect database source tables. Check the .env database name/user and PostGIS logs.' }
    $hasSource = (($sourceStatus | Out-String).Trim() -match 'present')

    $shouldImportSource = $ForceSourceImport -or (-not $hasSource)
    if ($shouldImportSource) {
        if ($ForceSourceImport) {
            Write-Host 'WARNING: a full source re-import drops raw OSM tables and all derived graph/traffic data.' -ForegroundColor Red
            $confirmation = Read-Host 'Type REIMPORT to confirm the destructive source reset'
            if ($confirmation -cne 'REIMPORT') { throw 'Source re-import cancelled. The existing database was not reset.' }
        }

        if (-not $ForceDownload) {
            & "$PSScriptRoot\download-kosovo-osm.ps1"
            if (-not $?) { throw 'OSM download failed.' }
        }

        Write-Host 'Preparing a clean raw OSM source import...' -ForegroundColor Yellow
        $exitCode = Invoke-ProjectPsql -DatabaseSettings $db -PsqlArguments @('-f', '/sql/00_prepare_import.sql')
        if ($exitCode -ne 0) { throw 'Database preparation failed.' }

        Write-Host 'Building the osm2pgsql importer image...' -ForegroundColor Cyan
        docker compose --profile import build osm-importer
        if ($LASTEXITCODE -ne 0) { throw 'Could not build the OSM importer image.' }

        Write-Host 'Importing raw Kosovo OSM data...' -ForegroundColor Yellow
        docker compose --profile import run --rm osm-importer
        if ($LASTEXITCODE -ne 0) { throw 'Raw OSM import failed. Inspect the importer output before retrying.' }
    } else {
        Write-Host 'Raw OSM source tables already exist. Skipping PBF download and osm2pgsql import.' -ForegroundColor Green
        Write-Host 'Only the derived Prishtina road graph will be built.' -ForegroundColor Green
    }

    & "$PSScriptRoot\build-road-network.ps1"
    if (-not $?) { throw 'Road-network build failed.' }
} finally {
    Pop-Location
}
