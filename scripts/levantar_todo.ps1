# Levanta lo que corre en esta PC y muestra que quedo andando.
#
# Uso:  doble clic en scripts\levantar_todo.bat
#       Doble clic en scripts\estado_todo.bat para mirar sin tocar nada.
#       -SinNavegador levanta todo pero no abre ninguna ventana.
#
# El bot NO se levanta desde aca: vive en el VPS y corre con esta PC prendida o
# apagada. Este script solo mira si esta vivo y dice que hacer si no.
# El detalle pieza por pieza esta en docs\MANUAL.md.

param([switch]$SoloMirar, [switch]$SinNavegador, [string]$Vps)

$RAIZ = Split-Path -Parent $PSScriptRoot
$HTML = Join-Path ([Environment]::GetFolderPath('Desktop')) "alpha-bot-reino.html"
$script:problemas = 0

function Linea-Del-Env([string]$nombre) {
    $f = Join-Path $RAIZ ".env"
    if (-not (Test-Path $f)) { return "" }
    return ((Get-Content $f | Where-Object { $_ -match "^$nombre=" } | Select-Object -First 1) -replace "^$nombre=", "").Trim()
}

function Puerto-Abierto([int]$puerto) {
    $c = New-Object Net.Sockets.TcpClient
    try { $c.Connect("127.0.0.1", $puerto); return $true } catch { return $false } finally { $c.Close() }
}

function Contesta([string]$url) {
    try { return (Invoke-WebRequest -UseBasicParsing -TimeoutSec 4 $url).StatusCode -eq 200 } catch { return $false }
}

function Fila([string]$nombre, [bool]$bien, [string]$detalle, [string]$arreglo) {
    if ($bien) {
        Write-Host ("  [ OK  ] {0,-24} {1}" -f $nombre, $detalle) -ForegroundColor Green
    } else {
        $script:problemas++
        Write-Host ("  [FALLA] {0,-24} {1}" -f $nombre, $detalle) -ForegroundColor Red
        if ($arreglo) { Write-Host "          -> $arreglo" -ForegroundColor Yellow }
    }
}

if (-not $SoloMirar) {
    Write-Host "=== Tablero ===" -ForegroundColor Cyan
    & (Join-Path $PSScriptRoot "ver_tablero.ps1") -SinNavegador:$SinNavegador
    Write-Host ""
    Write-Host "=== Chat y maqueta ===" -ForegroundColor Cyan
    & (Join-Path $PSScriptRoot "abrir_reino.ps1") -SinNavegador:$SinNavegador
    Write-Host ""
}

Write-Host "=== Como quedo todo ===" -ForegroundColor Cyan

# El bot, en el VPS
if (-not $Vps) { $Vps = Linea-Del-Env "VPS_SSH_HOST" }
$salida = ""
if ($Vps) { $salida = (cmd /c "ssh -o BatchMode=yes -o ConnectTimeout=8 $Vps systemctl is-active alpha-bot 2>nul" | Select-Object -First 1) }
$detalle = if ($salida) { "$salida (en el VPS)" } else { "no se pudo consultar por SSH" }
Fila "Bot" ($salida -eq "active") $detalle "Mira la seccion 'El bot' de docs\MANUAL.md"

# Lo que corre en esta PC
Fila "Tunel al VPS" (Puerto-Abierto 5433) "puerto 5433" "Doble clic en scripts\ver_tablero.bat"
cmd /c "docker info >nul 2>&1"
$dockerBien = $LASTEXITCODE -eq 0
Fila "Docker" $dockerBien "" "Abri Docker Desktop y espera a que diga que esta corriendo"
# 127.0.0.1 y no 'localhost': Grafana escucha solo ahi (ver ver_tablero.ps1).
Fila "Tablero Grafana" (Contesta "http://127.0.0.1:3010/login") "http://localhost:3010" "Doble clic en scripts\ver_tablero.bat"

$clave = Linea-Del-Env "DEEPSEEK_API_KEY"
Fila "Clave de DeepSeek" ([bool]$clave) "en el .env de esta PC" "Sin la clave el chat no anda: falta DEEPSEEK_API_KEY en el .env"
Fila "Maqueta" (Test-Path $HTML) "alpha-bot-reino.html en el Escritorio" "La maqueta no esta en el Escritorio: el chat no tiene que mostrar"

$chatBien = Contesta "http://127.0.0.1:8377/api/vivo"
$detalle = "http://127.0.0.1:8377"
if ($chatBien) {
    try {
        $e = Invoke-RestMethod -TimeoutSec 15 "http://127.0.0.1:8377/api/estado"
        if ($e.ok) { $detalle = "$detalle  saldo US$ $($e.saldo), mes US$ $($e.mes) de $($e.tope)" }
        else { $chatBien = $false; $detalle = "$($e.motivo)" }
    } catch { $chatBien = $false; $detalle = "el servidor no pudo consultar a DeepSeek" }
}
Fila "Chat" $chatBien $detalle "Doble clic en scripts\abrir_reino.bat"

Write-Host ""
if ($script:problemas -eq 0) {
    Write-Host "Todo andando." -ForegroundColor Green
    exit 0
}
Write-Host "Hay $($script:problemas) cosa(s) para mirar. Detalle: docs\MANUAL.md" -ForegroundColor Yellow
exit 1
