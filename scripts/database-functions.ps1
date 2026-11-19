# Shared helpers for PowerShell 5.1 and PowerShell 7.
# Read the same simple KEY=value entries that Docker Compose reads from .env.
function Get-ProjectDatabaseSettings {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ProjectRoot
    )

    $settings = @{
        Database = 'prishtina_traffic'
        User = 'traffic_dev'
    }

    $envPath = Join-Path $ProjectRoot '.env'
    if (Test-Path -LiteralPath $envPath) {
        foreach ($line in Get-Content -LiteralPath $envPath) {
            if ($line -match '^\s*(POSTGRES_DB|POSTGRES_USER)\s*=\s*(.*?)\s*$') {
                $key = $Matches[1]
                $value = $Matches[2].Trim()
                if ($value.Length -ge 2) {
                    if (($value.StartsWith('"') -and $value.EndsWith('"')) -or
                        ($value.StartsWith("'") -and $value.EndsWith("'"))) {
                        $value = $value.Substring(1, $value.Length - 2)
                    }
                }
                if ($key -eq 'POSTGRES_DB') { $settings.Database = $value }
                if ($key -eq 'POSTGRES_USER') { $settings.User = $value }
            }
        }
    }

    return [pscustomobject]$settings
}

function Invoke-ProjectPsql {
    param(
        [Parameter(Mandatory = $true)]
        [psobject]$DatabaseSettings,

        [Parameter(Mandatory = $true)]
        [string[]]$PsqlArguments
    )

    # Invoke psql directly in the container. Avoid `sh -lc` here: nested
    # single-quote escaping caused to_regclass('public.table') checks to be
    # altered by the shell and falsely report existing tables as missing.
    $dockerArguments = @(
        'compose', 'exec', '-T', 'postgis',
        'psql', '-v', 'ON_ERROR_STOP=1',
        '-U', $DatabaseSettings.User,
        '-d', $DatabaseSettings.Database
    ) + $PsqlArguments

    & docker @dockerArguments | Out-Host
    return $LASTEXITCODE
}
