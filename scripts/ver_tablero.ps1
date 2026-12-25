# Abre el tablero del bot: levanta el tunel al VPS, arranca Docker y Grafana y
# abre el navegador en el dashboard de la estrategia que esta corriendo.
#
# Uso:  powershell -ExecutionPolicy Bypass -File "scripts\ver_tablero.ps1"
#       Con -SinNavegador levanta todo pero no abre ninguna ventana.
#
# Es idempotente: si el tunel o Grafana ya estan levantados, no los duplica.
# El host del VPS sale del .env (que esta gitignoreado), asi la IP no queda
# hardcodeada en codigo versionado.
#
# Si algo no levanta lo dice y sale con error. Antes imprimia "Grafana lista"
# y "Tunel arriba" aunque hubieran fallado, porque mostraba el cartel al
# terminar de esperar, sin mirar si la espera habia dado resultado.

param([switch]$SinNavegador)

$ErrorActionPreference = "Stop"
$RAIZ = Split-Path -Parent $PSScriptRoot
$PUERTO_TUNEL = 5433
$PUERTO_GRAFANA = 3010
$DASHBOARD = "http://localhost:$PUERTO_GRAFANA/d/llm-main"
# Grafana escucha solo en 127.0.0.1 (docker-compose.yml). Para comprobar que contesta
# se usa esa direccion y no 'localhost': PowerShell prueba primero ::1, que esta
# cerrado, y tarda 2 segundos en rendirse; con -TimeoutSec 2 nunca llegaba a 127.0.0.1.
# El navegador si resuelve 'localhost' bien, por eso el tablero se abre con ese nombre.
$GRAFANA_LOCAL = "http://127.0.0.1:$PUERTO_GRAFANA"
$ESPERA_DOCKER_S = 120

function Puerto-Abierto([int]$puerto) {
    $c = New-Object Net.Sockets.TcpClient
    try { $c.Connect("127.0.0.1", $puerto); return $true } catch { return $false } finally { $c.Close() }
}

# Por cmd: PowerShell 5 convierte el stderr de docker en un error que corta el script.
function Docker-Responde {
    cmd /c "docker info >nul 2>&1"
    return ($LASTEXITCODE -eq 0)
}

function Fallar([string]$mensaje) {
    Write-Host "      NO LEVANTO: $mensaje" -ForegroundColor Red
    exit 1
}

# --- host del VPS, desde .env ------------------------------------------------
$envFile = Join-Path $RAIZ ".env"
if (-not (Test-Path $envFile)) { Fallar "No existe $envFile" }
$vpsHost = (Get-Content $envFile | Where-Object { $_ -match '^VPS_SSH_HOST=' } |
            Select-Object -First 1) -replace '^VPS_SSH_HOST=', ''
if (-not $vpsHost) { Fallar "Falta VPS_SSH_HOST en .env (formato: deploy@1.2.3.4)" }

# --- 1. tunel SSH al VPS -----------------------------------------------------
if (Puerto-Abierto $PUERTO_TUNEL) {
    Write-Host "[1/3] Tunel ya estaba levantado (puerto $PUERTO_TUNEL)." -ForegroundColor DarkGray
} else {
    Write-Host "[1/3] Levantando tunel al VPS..." -ForegroundColor Cyan
    Start-Process powershell -ArgumentList '-ExecutionPolicy', 'Bypass', '-File', "`"$RAIZ\scripts\vps_tunnel.ps1`"" -WindowStyle Minimized
    # El tunel tarda un par de segundos en aceptar conexiones.
    for ($i = 0; $i -lt 15 -and -not (Puerto-Abierto $PUERTO_TUNEL); $i++) { Start-Sleep -Seconds 1 }
    if (-not (Puerto-Abierto $PUERTO_TUNEL)) {
        Fallar "el tunel no abrio el puerto $PUERTO_TUNEL. Probalo a mano: ssh $vpsHost"
    }
    Write-Host "      Tunel arriba." -ForegroundColor Green
}

# --- 2. Docker y Grafana de la estrategia viva --------------------------------
Write-Host "[2/3] Levantando Grafana (trader DeepSeek)..." -ForegroundColor Cyan
if (-not (Docker-Responde)) {
    if (-not (Get-Process "Docker Desktop" -ErrorAction SilentlyContinue)) {
        $exe = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
        if (-not (Test-Path $exe)) { Fallar "no encuentro Docker Desktop. Abrilo a mano." }
        Write-Host "      Abriendo Docker Desktop..." -ForegroundColor DarkGray
        Start-Process $exe
    }
    Write-Host "      Esperando a Docker (hasta $ESPERA_DOCKER_S segundos)..." -ForegroundColor DarkGray
    for ($i = 0; $i -lt $ESPERA_DOCKER_S -and -not (Docker-Responde); $i += 3) { Start-Sleep -Seconds 3 }
    if (-not (Docker-Responde)) { Fallar "Docker no arranco. Abri Docker Desktop y mira que dice." }
}
Push-Location $RAIZ
cmd /c "docker compose up -d grafana-llm >nul 2>&1"
$salidaCompose = $LASTEXITCODE
Pop-Location
if ($salidaCompose -ne 0) { Fallar "docker compose no pudo levantar grafana-llm. Corre el comando a mano para ver el error." }

# Esperar a que Grafana conteste antes de abrir el navegador, si no se ve el
# error de "no se puede acceder a este sitio" y parece que algo esta roto.
$lista = $false
for ($i = 0; $i -lt 30 -and -not $lista; $i++) {
    try {
        $r = Invoke-WebRequest "$GRAFANA_LOCAL/login" -UseBasicParsing -TimeoutSec 2
        $lista = $r.StatusCode -eq 200
    } catch { Start-Sleep -Seconds 1 }
}
if (-not $lista) { Fallar "Grafana no contesta en el puerto $PUERTO_GRAFANA. Mira: docker logs alpha_bot_grafana_llm" }
Write-Host "      Grafana lista." -ForegroundColor Green

# --- 3. abrir el tablero -----------------------------------------------------
if (-not $SinNavegador) {
    Write-Host "[3/3] Abriendo $DASHBOARD" -ForegroundColor Cyan
    Start-Process $DASHBOARD
}

Write-Host ""
Write-Host "Usuario: admin   (la clave esta en .env como GRAFANA_ADMIN_PASSWORD)" -ForegroundColor Yellow
Write-Host "Cajas archivadas:  3013 = trend   |   3012 = carry   |   3011 = futuros" -ForegroundColor DarkGray
Write-Host "  (se levantan con: docker compose up -d grafana-trend)" -ForegroundColor DarkGray
