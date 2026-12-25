# Mirror de la base del VPS a esta PC.
#
# Uso:  powershell -ExecutionPolicy Bypass -File "scripts\backup_vps.ps1"
#       (o doble clic en scripts\backup_vps.bat)
#
# Que hace: pide al VPS un dump completo comprimido de la DB, se lo trae,
# verifica que no llego cortado, y borra los backups viejos dejando los
# ultimos RETENER. El dump se genera EN EL VPS a proposito: alla corre
# PostgreSQL 16 y aca hay 18, y un pg_dump 18 contra un server 16 falla.
#
# Es seguro correrlo cuantas veces quieras: cada corrida escribe un archivo
# nuevo con fecha y hora, no pisa nada.

$ErrorActionPreference = "Stop"
$RAIZ = Split-Path -Parent $PSScriptRoot
$DESTINO = Join-Path $RAIZ "backups"
$RETENER = 10          # cuantos backups conservar
$MINIMO_MB = 5         # un dump sano pesa decenas de MB; menos que esto es sospechoso

# --- host del VPS, desde .env (gitignoreado, la IP no queda en el repo) ------
$envFile = Join-Path $RAIZ ".env"
if (-not (Test-Path $envFile)) { Write-Error "No existe $envFile"; exit 1 }
$vpsHost = (Get-Content $envFile | Where-Object { $_ -match '^VPS_SSH_HOST=' } |
            Select-Object -First 1) -replace '^VPS_SSH_HOST=', ''
if (-not $vpsHost) {
    Write-Error "Falta VPS_SSH_HOST en .env (formato: deploy@1.2.3.4)"; exit 1
}

New-Item -ItemType Directory -Force -Path $DESTINO | Out-Null
$sello = Get-Date -Format "yyyyMMdd_HHmm"
$archivo = Join-Path $DESTINO "backup_vps_$sello.dump"
$remoto = "/tmp/alpha_bot_backup_$sello.dump"

# --- 1. generar el dump en el VPS -------------------------------------------
Write-Host "[1/4] Generando dump en el VPS..." -ForegroundColor Cyan
# -Fc = formato comprimido de postgres (se restaura con pg_restore).
# La password sale del .env del VPS, no viaja por la linea de comandos.
# umask 077 solo para este comando: el dump nace 600 (solo deploy lo lee).
# Sin esto nacia 664 por el umask 0002 de deploy, y en /tmp lo podia leer
# cualquier usuario de la maquina mientras se descargaba. El umask global de
# deploy no se toca: afectaria a los logs y demas archivos del bot.
$cmdRemoto = @'
set -e
umask 077
cd /home/deploy/alpha_bot
PGPASSWORD=$(grep '^POSTGRES_PASSWORD=' .env | cut -d= -f2-) \
  pg_dump -h localhost -U postgres -d alpha_bot -Fc -f REMOTO
ls -l REMOTO | awk '{print $5}'
'@ -replace 'REMOTO', $remoto

$bytesRemotos = ssh -o BatchMode=yes $vpsHost $cmdRemoto
if ($LASTEXITCODE -ne 0) { Write-Error "El dump fallo en el VPS."; exit 1 }
Write-Host "      Dump generado ($([math]::Round($bytesRemotos/1MB,1)) MB)." -ForegroundColor Green

# --- 2. traerlo ---------------------------------------------------------------
Write-Host "[2/4] Descargando..." -ForegroundColor Cyan
scp -q $vpsHost`:$remoto $archivo
if ($LASTEXITCODE -ne 0) { Write-Error "Fallo la descarga."; exit 1 }

# --- 3. verificar que llego entero -------------------------------------------
Write-Host "[3/4] Verificando..." -ForegroundColor Cyan
$bytesLocales = (Get-Item $archivo).Length
if ($bytesLocales -ne [int64]$bytesRemotos) {
    Remove-Item $archivo -Force
    Write-Error "Descarga incompleta ($bytesLocales de $bytesRemotos bytes). Backup descartado."
    exit 1
}
if ($bytesLocales -lt ($MINIMO_MB * 1MB)) {
    Remove-Item $archivo -Force
    Write-Error "El dump pesa menos de $MINIMO_MB MB. Algo salio mal. Backup descartado."
    exit 1
}
# El VPS ya no necesita la copia.
ssh -o BatchMode=yes $vpsHost "rm -f $remoto" | Out-Null

# --- 4. rotar los viejos ------------------------------------------------------
Write-Host "[4/4] Rotando (conservo los ultimos $RETENER)..." -ForegroundColor Cyan
$viejos = Get-ChildItem $DESTINO -Filter "backup_vps_*.dump" |
          Sort-Object LastWriteTime -Descending | Select-Object -Skip $RETENER
foreach ($v in $viejos) {
    Remove-Item $v.FullName -Force
    Write-Host "      Borrado: $($v.Name)" -ForegroundColor DarkGray
}

Write-Host ""
Write-Host "Backup OK: $archivo" -ForegroundColor Green
Write-Host "($([math]::Round($bytesLocales/1MB,1)) MB)" -ForegroundColor Green
Write-Host ""
Write-Host "Para restaurarlo algun dia:" -ForegroundColor Yellow
Write-Host "  pg_restore -h localhost -U postgres -d alpha_bot --clean --if-exists `"$archivo`"" -ForegroundColor DarkGray
