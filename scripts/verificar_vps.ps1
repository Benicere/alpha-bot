# Compara el codigo de esta PC contra el que corre en el VPS.
#
# Uso:  powershell -ExecutionPolicy Bypass -File "scripts\verificar_vps.ps1"
#       (o doble clic en scripts\verificar_vps.bat)
#
# NO toca nada: solo mira y avisa. Compara archivo por archivo de src/ y
# config/ y dice cuales difieren, cuales faltan en el VPS y cuales existen
# alla pero no aca (archivos fantasma, como el src/logging.py que quedo de
# un refactor de mayo y nadie noto hasta septiembre).
#
# Los finales de linea se ignoran a proposito: Windows guarda CRLF y Linux
# LF, asi que un archivo identico da hash distinto si no se normaliza. Sin
# eso, TODOS los archivos aparecerian como diferentes y el reporte seria
# ruido inutil.

$ErrorActionPreference = "Stop"
$RAIZ = Split-Path -Parent $PSScriptRoot
$REMOTO = "/home/deploy/alpha_bot"

# Que comparar. Se deja afuera .env (tiene secretos y es distinto a proposito:
# la DB local y la del VPS no comparten password) y los .pyc.
$CARPETAS = @("src", "config")

# --- host del VPS, desde .env (gitignoreado, la IP no queda en el repo) ------
$envFile = Join-Path $RAIZ ".env"
if (-not (Test-Path $envFile)) { Write-Error "No existe $envFile"; exit 1 }
$vpsHost = (Get-Content $envFile | Where-Object { $_ -match '^VPS_SSH_HOST=' } |
            Select-Object -First 1) -replace '^VPS_SSH_HOST=', ''
if (-not $vpsHost) {
    Write-Error "Falta VPS_SSH_HOST en .env (formato: deploy@1.2.3.4)"; exit 1
}

Write-Host "Comparando $($CARPETAS -join ', ') contra el VPS..." -ForegroundColor Cyan
Write-Host ""

# --- hashes del VPS -----------------------------------------------------------
# tr -d '\r' normaliza los finales de linea antes de hashear.
$patron = ($CARPETAS | ForEach-Object { $_ }) -join " "
$cmdRemoto = @"
cd $REMOTO 2>/dev/null || exit 1
find $patron -type f \( -name '*.py' -o -name '*.yaml' \) 2>/dev/null | sort | while read f; do
  echo "`$(tr -d '\r' < "`$f" | md5sum | cut -d' ' -f1) `$f"
done
"@

$salidaRemota = ssh -o BatchMode=yes -o ConnectTimeout=20 $vpsHost $cmdRemoto
if ($LASTEXITCODE -ne 0) {
    Write-Error "No se pudo leer el VPS (ssh fallo). Hay internet? El VPS esta prendido?"
    exit 1
}

$hashVps = @{}
foreach ($linea in $salidaRemota) {
    if ($linea -match '^([0-9a-f]{32})\s+(.+)$') { $hashVps[$Matches[2]] = $Matches[1] }
}
if ($hashVps.Count -eq 0) { Write-Error "El VPS no devolvio ningun archivo. Ruta mal?"; exit 1 }

# --- hashes locales -----------------------------------------------------------
$md5 = [System.Security.Cryptography.MD5]::Create()
$hashLocal = @{}
foreach ($carpeta in $CARPETAS) {
    $base = Join-Path $RAIZ $carpeta
    if (-not (Test-Path $base)) { continue }
    Get-ChildItem $base -Recurse -File -Include *.py, *.yaml | ForEach-Object {
        # Misma normalizacion que en el VPS: sacar los \r antes de hashear.
        # El @() envuelve el resultado en array: sin eso, un archivo vacio
        # (o de un solo \r, como algun __init__.py) devuelve $null y
        # ComputeHash revienta.
        $bytes = [byte[]]@([System.IO.File]::ReadAllBytes($_.FullName) |
                           Where-Object { $_ -ne 13 })
        $hash = ($md5.ComputeHash($bytes) | ForEach-Object { $_.ToString("x2") }) -join ""
        $rel = $_.FullName.Substring($RAIZ.Length + 1).Replace('\', '/')
        $hashLocal[$rel] = $hash
    }
}

# --- comparar -----------------------------------------------------------------
$difieren = @(); $faltanEnVps = @(); $soloEnVps = @()

foreach ($archivo in $hashLocal.Keys) {
    if (-not $hashVps.ContainsKey($archivo)) { $faltanEnVps += $archivo }
    elseif ($hashVps[$archivo] -ne $hashLocal[$archivo]) { $difieren += $archivo }
}
foreach ($archivo in $hashVps.Keys) {
    if (-not $hashLocal.ContainsKey($archivo)) { $soloEnVps += $archivo }
}

# --- reporte ------------------------------------------------------------------
if ($difieren.Count -gt 0) {
    Write-Host "DISTINTOS - estan en los dos lados pero con contenido diferente:" -ForegroundColor Red
    $difieren | Sort-Object | ForEach-Object { Write-Host "   $_" -ForegroundColor Red }
    Write-Host ""
}
if ($faltanEnVps.Count -gt 0) {
    Write-Host "FALTAN EN EL VPS - existen aca y alla no:" -ForegroundColor Yellow
    $faltanEnVps | Sort-Object | ForEach-Object { Write-Host "   $_" -ForegroundColor Yellow }
    Write-Host ""
}
if ($soloEnVps.Count -gt 0) {
    Write-Host "FANTASMAS - estan en el VPS pero no aca (sobras de deploys viejos):" -ForegroundColor Magenta
    $soloEnVps | Sort-Object | ForEach-Object { Write-Host "   $_" -ForegroundColor Magenta }
    Write-Host ""
}

$total = $difieren.Count + $faltanEnVps.Count + $soloEnVps.Count
if ($total -eq 0) {
    Write-Host "TODO IGUAL: $($hashLocal.Count) archivos coinciden." -ForegroundColor Green
    Write-Host "El VPS corre exactamente el codigo que tenes aca." -ForegroundColor Green
} else {
    Write-Host "$total diferencia(s). Revisalas antes de sacar conclusiones del bot:" -ForegroundColor Yellow
    Write-Host "lo que corre alla no es lo que ves aca." -ForegroundColor Yellow
}
Write-Host ""
Write-Host "(Compare $($hashLocal.Count) archivos locales contra $($hashVps.Count) del VPS.)" -ForegroundColor DarkGray
exit 0
