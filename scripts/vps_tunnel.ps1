# SSH Tunnel to VPS PostgreSQL
# Maps VPS postgres (5432) to localhost:5433
# Auto-reconnects if connection drops
#
# El host del VPS sale de la variable VPS_SSH_HOST o, si no esta, del .env.
# Tiene que andar solo: al iniciar la PC nadie definio ninguna variable, y antes
# de leer el .env este script salia con error sin que nadie se enterara.

param([int]$PuertoLocal = 5433)

$VPS_HOST = $env:VPS_SSH_HOST
if (-not $VPS_HOST) {
    $envFile = Join-Path (Split-Path -Parent $PSScriptRoot) ".env"
    if (Test-Path $envFile) {
        $VPS_HOST = (Get-Content $envFile | Where-Object { $_ -match '^VPS_SSH_HOST=' } |
                     Select-Object -First 1) -replace '^VPS_SSH_HOST=', ''
    }
}
if (-not $VPS_HOST) {
    Write-Error "Falta VPS_SSH_HOST en el .env (formato: deploy@1.2.3.4)."
    exit 1
}
$REMOTE_PORT = 5432

while ($true) {
    Write-Host "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] Connecting SSH tunnel to VPS..."
    ssh -N -L "${PuertoLocal}:localhost:${REMOTE_PORT}" `
        -o ServerAliveInterval=60 `
        -o ServerAliveCountMax=3 `
        -o ExitOnForwardFailure=yes `
        -o BatchMode=yes `
        $VPS_HOST
    Write-Host "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] Tunnel disconnected. Reconnecting in 10s..."
    Start-Sleep -Seconds 10
}
