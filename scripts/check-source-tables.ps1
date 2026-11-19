$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\database-functions.ps1"
Push-Location $ProjectRoot
try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker CLI not found.' }
    if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env' }
    $db = Get-ProjectDatabaseSettings -ProjectRoot $ProjectRoot
    Write-Host "Inspecting database '$($db.Database)' as '$($db.User)'..." -ForegroundColor Cyan
    & docker compose exec -T postgis psql -U $db.User -d $db.Database -c "SELECT current_database() AS database, current_user AS db_user, current_schema() AS schema;" -c "SELECT schemaname, tablename FROM pg_tables WHERE tablename IN ('road_ways','traffic_control_nodes') ORDER BY schemaname, tablename;"
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect PostGIS source tables. Is the postgis service running?' }
    Write-Host "`nIf both tables are listed, their row counts are:" -ForegroundColor Cyan
    & docker compose exec -T postgis psql -U $db.User -d $db.Database -c "SELECT (SELECT count(*) FROM public.road_ways) AS road_ways_rows, (SELECT count(*) FROM public.traffic_control_nodes) AS traffic_control_nodes_rows;"
    if ($LASTEXITCODE -ne 0) { throw 'The source-table count query failed. Review the table listing above.' }
} finally {
    Pop-Location
}
