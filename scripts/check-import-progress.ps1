$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\database-functions.ps1"
Push-Location $ProjectRoot
try {
    if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env' }
    $db = Get-ProjectDatabaseSettings -ProjectRoot $ProjectRoot

    Write-Host 'Docker Compose services:' -ForegroundColor Cyan
    docker compose ps
    if ($LASTEXITCODE -ne 0) { throw 'Could not read Docker Compose status.' }

    Write-Host "`nPostgreSQL active statements (database: $($db.Database)):`n" -ForegroundColor Cyan
    $activityQuery = "SELECT pid,state,wait_event_type,wait_event,now()-query_start AS duration,left(query,240) AS query FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() ORDER BY query_start;"
    $exitCode = Invoke-ProjectPsql -DatabaseSettings $db -PsqlArguments @('-x', '-c', $activityQuery)
    if ($exitCode -ne 0) { throw 'Could not inspect PostgreSQL activity.' }

    Write-Host "`nDatabase table row estimates:`n" -ForegroundColor Cyan
    $tableQuery = 'SELECT schemaname,relname,n_live_tup FROM pg_stat_user_tables ORDER BY schemaname,relname;'
    $exitCode = Invoke-ProjectPsql -DatabaseSettings $db -PsqlArguments @('-c', $tableQuery)
    if ($exitCode -ne 0) { throw 'Could not inspect database table statistics.' }
} finally {
    Pop-Location
}
