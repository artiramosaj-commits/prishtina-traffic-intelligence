param(
    [switch]$ForceDownload
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DataDirectory = Join-Path $ProjectRoot 'data\osm'
$PbfPath = Join-Path $DataDirectory 'kosovo-latest.osm.pbf'
$Url = 'https://download.geofabrik.de/europe/kosovo-latest.osm.pbf'

New-Item -ItemType Directory -Force -Path $DataDirectory | Out-Null

if ((Test-Path $PbfPath) -and -not $ForceDownload) {
    $existing = Get-Item $PbfPath
    if ($existing.Length -gt 5MB) {
        Write-Host "Kosovo OSM extract already exists: $([math]::Round($existing.Length / 1MB, 1)) MB" -ForegroundColor Green
        Write-Host 'Use -ForceDownload to replace it.'
        exit 0
    }
    Remove-Item $PbfPath -Force
}

Write-Host 'Downloading the Kosovo OpenStreetMap extract...' -ForegroundColor Cyan
Write-Host $Url
$TempPath = "$PbfPath.download"
try {
    Invoke-WebRequest -Uri $Url -OutFile $TempPath
    $download = Get-Item $TempPath
    if ($download.Length -lt 5MB) {
        throw "Downloaded file is unexpectedly small ($($download.Length) bytes)."
    }
    Move-Item -Path $TempPath -Destination $PbfPath -Force
    Write-Host "Download complete: $([math]::Round((Get-Item $PbfPath).Length / 1MB, 1)) MB" -ForegroundColor Green
} catch {
    if (Test-Path $TempPath) { Remove-Item $TempPath -Force }
    throw
}
