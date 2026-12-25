# Carga la clave de DeepSeek en el VPS y verifica que ande.
#
# Uso:  1. En el .env de ESTA PC (carpeta del proyecto) agrega una linea:
#             DEEPSEEK_API_KEY=sk-...
#       2. Doble clic en scripts\cargar_clave_deepseek.bat
#
# Que hace: copia la clave al .env del VPS y le pregunta a DeepSeek si la acepta
# y cuanto saldo hay. El bot la toma SOLO en su proxima vuelta (cada 15 minutos):
# no hay que reiniciar nada. El experimento arranca desde las 16:30 de Nueva
# York, como todas las decisiones (si ya pasaron, en esa misma vuelta).
#
# La clave viaja por la entrada estandar de ssh, NO como argumento: un argumento
# queda visible en la lista de procesos del VPS mientras corre. Nunca se imprime.
# Si ya habia una clave en el VPS, se reemplaza (no se duplica la linea).
#
# -EnvLocal, -ArchivoRemoto y -SinVerificar existen para probar el script contra
# archivos de prueba sin tocar los .env reales.

param(
    [string]$EnvLocal = "",
    [string]$ArchivoRemoto = "/home/deploy/alpha_bot/.env",
    [switch]$SinVerificar
)

$ErrorActionPreference = "Stop"
$RAIZ = Split-Path -Parent $PSScriptRoot
$envFile = if ($EnvLocal) { $EnvLocal } else { Join-Path $RAIZ ".env" }
if (-not (Test-Path $envFile)) { Write-Error "No existe $envFile"; exit 1 }

$lineas = Get-Content $envFile
$vpsHost = ($lineas | Where-Object { $_ -match '^VPS_SSH_HOST=' } |
            Select-Object -First 1) -replace '^VPS_SSH_HOST=', ''
if (-not $vpsHost) { Write-Error "Falta VPS_SSH_HOST en .env"; exit 1 }

$clave = ($lineas | Where-Object { $_ -match '^DEEPSEEK_API_KEY=' } |
          Select-Object -First 1) -replace '^DEEPSEEK_API_KEY=', ''
if ($clave) { $clave = $clave.Trim().Trim('"').Trim("'") }
if (-not $clave) {
    Write-Host ""
    Write-Host "Todavia no hay clave en el .env de esta PC." -ForegroundColor Yellow
    Write-Host "Abri $envFile y agrega una linea asi (con tu clave):" -ForegroundColor Yellow
    Write-Host "    DEEPSEEK_API_KEY=sk-..." -ForegroundColor Cyan
    Write-Host "Despues volve a correr este script."
    exit 1
}
$final = $clave.Substring([Math]::Max(0, $clave.Length - 4))
Write-Host "[1/2] Copiando la clave (termina en ...$final) al VPS..." -ForegroundColor Cyan

# Sin comillas dobles adentro a proposito: PowerShell 5.1 las rompe al pasarlas a
# un programa nativo (es el bug que tuvo el paso 5 del deploy el 10/09/2026).
#
# El tr -cd deja SOLO los caracteres que puede tener una clave. Medido el
# 02/11/2026 probando este script: PowerShell le pegaba adelante una marca BOM
# (tres bytes invisibles) y atras un \r, y la clave llegaba al VPS como
# "<BOM>sk-..." — DeepSeek la habria rechazado y el error no se veia a simple
# vista. Se corrige de los dos lados: sin BOM al mandar, y filtrado al recibir.
$cmd = @'
read -r k; k=$(printf %s $k | tr -cd 'A-Za-z0-9_-'); f=ARCHIVO; touch $f; grep -v '^DEEPSEEK_API_KEY=' $f > $f.tmp; printf 'DEEPSEEK_API_KEY=%s\n' $k >> $f.tmp; chmod 600 $f.tmp; mv $f.tmp $f; grep -c '^DEEPSEEK_API_KEY=' $f
'@ -replace 'ARCHIVO', $ArchivoRemoto

$OutputEncoding = New-Object System.Text.UTF8Encoding $false
$cuantas = $clave | ssh -o BatchMode=yes $vpsHost $cmd
if ($LASTEXITCODE -ne 0 -or "$cuantas".Trim() -ne "1") {
    Write-Error "No se pudo escribir la clave en el VPS (respuesta: $cuantas)."
    exit 1
}
Write-Host "      OK: quedo una sola linea DEEPSEEK_API_KEY en $ArchivoRemoto" -ForegroundColor Green

if ($SinVerificar) { exit 0 }

Write-Host "[2/2] Preguntandole a DeepSeek si la acepta..." -ForegroundColor Cyan
ssh -o BatchMode=yes $vpsHost "cd /home/deploy/alpha_bot && .venv/bin/python -m tools.ops.deepseek"
if ($LASTEXITCODE -eq 0) {
    Write-Host ""
    # La hora de la decision, pasada a la hora de esta PC: 16:30 de Nueva York con
    # su horario de verano (Windows lo sabe por la zona "Eastern Standard Time").
    $ny = [TimeZoneInfo]::FindSystemTimeZoneById("Eastern Standard Time")
    $ahoraNy = [TimeZoneInfo]::ConvertTimeFromUtc([DateTime]::UtcNow, $ny)
    if ($ahoraNy.TimeOfDay -ge [TimeSpan]::FromHours(16.5)) {
        Write-Host "Listo. Ya pasaron las 16:30 de Nueva York: el experimento arranca solo en los proximos 15 minutos." -ForegroundColor Green
    } else {
        $local = [TimeZoneInfo]::ConvertTime($ahoraNy.Date.AddHours(16.5), $ny, [TimeZoneInfo]::Local)
        Write-Host ("Listo. El experimento arranca solo hoy a las {0:HH:mm} de esta PC (16:30 de Nueva York)." -f $local) -ForegroundColor Green
    }
    Write-Host "Tablero: scripts\ver_tablero.bat  (localhost:3010)" -ForegroundColor Green
} else {
    Write-Host ""
    Write-Host "La clave quedo copiada, pero DeepSeek no la acepto (ver arriba)." -ForegroundColor Red
    exit 1
}
