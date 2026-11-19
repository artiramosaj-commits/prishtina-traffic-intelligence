$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\database-functions.ps1"
Push-Location $ProjectRoot
try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Docker CLI not found. Install Docker Desktop and reopen PowerShell.'
    }
    docker info *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Docker Desktop engine is not running.' }

    if (-not (Test-Path '.env')) {
        Copy-Item '.env.example' '.env'
        Write-Host 'Created .env with local development credentials.' -ForegroundColor Yellow
    }
    $db = Get-ProjectDatabaseSettings -ProjectRoot $ProjectRoot

    Write-Host "Using database '$($db.Database)' as '$($db.User)'." -ForegroundColor DarkGray
    Write-Host 'Starting PostGIS...' -ForegroundColor Cyan
    docker compose up -d postgis
    if ($LASTEXITCODE -ne 0) { throw 'Could not start PostGIS.' }

    Write-Host 'Checking raw OSM source tables using a direct psql invocation...' -ForegroundColor Cyan
    $sourceQuery = "SELECT CASE WHEN to_regclass('public.road_ways') IS NOT NULL AND to_regclass('public.traffic_control_nodes') IS NOT NULL THEN 'present' ELSE 'missing' END;"
    $sourceStatus = & docker compose exec -T postgis psql -v ON_ERROR_STOP=1 -At -U $db.User -d $db.Database -c $sourceQuery
    $sourceExitCode = $LASTEXITCODE
    if ($sourceExitCode -ne 0) { throw 'Could not inspect source tables. Check .env settings and PostGIS logs.' }
    if (($sourceStatus | Out-String).Trim() -notmatch 'present') {
        Write-Host 'Database source-table diagnostic:' -ForegroundColor Yellow
        & docker compose exec -T postgis psql -U $db.User -d $db.Database -c "SELECT current_database(), current_user, current_schema();" -c "SELECT schemaname, tablename FROM pg_tables WHERE tablename IN ('road_ways','traffic_control_nodes') ORDER BY schemaname, tablename;"
        throw 'Raw OSM source tables were not found in the configured database. No tables were deleted. Run .\scripts\check-source-tables.ps1 and inspect its output before importing again.'
    }

    Write-Host 'Raw OSM source tables are present.' -ForegroundColor Green
    Write-Host 'Building the Prishtina road graph from the existing raw OSM tables...' -ForegroundColor Yellow
    Write-Host 'No OSM download or osm2pgsql import is performed by this command.' -ForegroundColor Green
    Write-Host 'Graph creation is transactional; Ctrl+C cancels the graph transaction without deleting raw OSM source tables.' -ForegroundColor DarkGray

    $exitCode = Invoke-ProjectPsql -DatabaseSettings $db -PsqlArguments @('-f', '/sql/01_build_road_network.sql', '-f', '/sql/02_traffic_schema.sql')
    if ($exitCode -ne 0) {
        throw 'Road graph build failed. Raw OSM source tables are preserved. Correct the reported issue and rerun this script.'
    }

    Write-Host 'Road graph build completed. Running validation...' -ForegroundColor Green
    $exitCode = Invoke-ProjectPsql -DatabaseSettings $db -PsqlArguments @('-f', '/sql/03_validation_queries.sql')
    if ($exitCode -ne 0) { throw 'Road graph exists, but validation failed. Inspect the SQL output.' }
} finally {
    Pop-Location
}
