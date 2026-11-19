$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectRoot
try {
    docker compose exec -T api python -m api.aggregate
    if ($LASTEXITCODE -ne 0) { throw 'Traffic aggregation failed. Check API container logs.' }
} finally {
    Pop-Location
}
