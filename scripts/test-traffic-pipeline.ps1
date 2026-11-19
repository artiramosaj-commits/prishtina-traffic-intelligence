$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectRoot
try {
    Write-Host 'Running transactional end-to-end traffic pipeline test...' -ForegroundColor Cyan
    Write-Warning 'This uses one labelled synthetic fixture. It tests matching, INSERT, aggregation and snapshot retrieval, then rolls back all changes.'
    docker compose exec -T api python -m api.pipeline_smoke_test
    if ($LASTEXITCODE -ne 0) {
        throw 'Traffic pipeline smoke test failed. No intentional data cleanup or database reset has been performed.'
    }
} finally {
    Pop-Location
}
