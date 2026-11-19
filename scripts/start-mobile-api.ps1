$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectRoot
try {
    if (-not (Test-Path '.env')) {
        Copy-Item '.env.example' '.env'
        Write-Host 'Created .env from local development defaults.' -ForegroundColor Yellow
    }

    $lines = @(Get-Content '.env' -Encoding UTF8)
    $keyLineIndex = -1
    $existingKey = ''
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match '^\s*MOBILE_INGEST_KEY\s*=\s*(.*)\s*$') {
            $keyLineIndex = $i
            $existingKey = $Matches[1].Trim().Trim('"').Trim("'")
            break
        }
    }

    if ($existingKey.Length -lt 32) {
        $bytes = New-Object byte[] 32
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        $mobileKey = ([BitConverter]::ToString($bytes)).Replace('-', '').ToLowerInvariant()
        $newLine = "MOBILE_INGEST_KEY=$mobileKey"
        if ($keyLineIndex -ge 0) { $lines[$keyLineIndex] = $newLine }
        else { $lines += $newLine }
        $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
        [System.IO.File]::WriteAllLines((Join-Path $ProjectRoot '.env'), $lines, $utf8NoBom)
        Write-Host 'Generated a random, scoped mobile ingest key in .env.' -ForegroundColor Green
    } else {
        $mobileKey = $existingKey
    }

    $port = 8091
    foreach ($line in (Get-Content '.env' -Encoding UTF8)) {
        if ($line -match '^\s*API_LAN_HOST_PORT\s*=\s*(\d+)\s*$') { $port = [int]$Matches[1] }
    }

    Write-Host 'Starting the optional mobile API listener on the private LAN...' -ForegroundColor Cyan
    docker compose --profile mobile-lan up -d --build api-lan
    if ($LASTEXITCODE -ne 0) { throw 'Could not build/start api-lan. Check Docker Desktop and compose output.' }

    $healthUrl = "http://127.0.0.1:$port/health"
    $healthy = $false
    for ($attempt = 1; $attempt -le 20; $attempt++) {
        try {
            $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 3
            if ($health.status -eq 'ok' -and $health.database -eq 'connected') { $healthy = $true; break }
        } catch { Start-Sleep -Seconds 2 }
    }
    if (-not $healthy) {
        docker compose logs --tail 80 api-lan
        throw "Mobile API did not become healthy at $healthUrl. Inspect logs above."
    }

    Write-Host ''
    Write-Host 'MOBILE API IS READY' -ForegroundColor Green
    Write-Host "Local health: $healthUrl" -ForegroundColor Green
    Write-Host 'Find the IPv4 address to enter in the phone app:' -ForegroundColor Cyan
    $addresses = @()
    try {
        $addresses = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
            Where-Object {
                $_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)' -and
                $_.IPAddress -notmatch '^127\.' -and $_.IPAddress -notmatch '^169\.254\.' -and
                $_.InterfaceAlias -notmatch 'vEthernet|Docker|WSL|Loopback|Virtual|TAP|Tailscale|ZeroTier'
            } |
            Select-Object IPAddress, InterfaceAlias -Unique
    } catch { }
    if ($addresses.Count -eq 0) {
        Write-Host 'Could not automatically find a private IPv4 address. Run: ipconfig' -ForegroundColor Yellow
    } else {
        foreach ($address in $addresses) { Write-Host "  $($address.InterfaceAlias): http://$($address.IPAddress):$port" -ForegroundColor White }
    }
    Write-Host ''
    Write-Host 'Mobile ingest key (paste into the app; do not share it):' -ForegroundColor Cyan
    Write-Host $mobileKey -ForegroundColor Yellow
    Write-Host ''
    Write-Host 'Requirements: phone and PC on the same trusted private Wi-Fi.' -ForegroundColor Yellow
    Write-Host 'Do not use a guest Wi-Fi, public hotspot, router port-forwarding, or expose this API to the internet.' -ForegroundColor Yellow
    Write-Host 'If Windows Firewall blocks the phone, allow TCP port ' -NoNewline
    Write-Host "$port" -ForegroundColor White -NoNewline
    Write-Host ' on the Private profile only (run this in elevated PowerShell if needed):'
    Write-Host "New-NetFirewallRule -DisplayName 'Prishtina Traffic Mobile API' -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow -Profile Private" -ForegroundColor Gray
} finally {
    Pop-Location
}
