$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\database-functions.ps1"
Push-Location $ProjectRoot
try {
    if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env' }
    $db = Get-ProjectDatabaseSettings -ProjectRoot $ProjectRoot
    $exitCode = Invoke-ProjectPsql -DatabaseSettings $db -PsqlArguments @('-f', '/sql/03_validation_queries.sql')
    if ($exitCode -ne 0) { throw 'Road-network validation failed. Ensure the road graph has been built.' }
} finally {
    Pop-Location
}
