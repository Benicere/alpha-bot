# Verifica que el VPS quedo bien despues de reiniciarlo (parches de kernel y libc).
#
# Uso:  powershell -ExecutionPolicy Bypass -File "scripts\verificar_post_reinicio.ps1"
#       (o doble clic en scripts\verificar_post_reinicio.bat)
#
# NO toca nada: solo mira por SSH y dice OK o FALLA en cada punto.
#   1. El VPS contesta por SSH (si recien lo reiniciaste, espera hasta -EsperarMinutos).
#   2. Corre el kernel mas nuevo de los instalados en /boot.
#      Y el swap de 2 GB volvio solo.
#   3. Ya no existe /var/run/reboot-required (no quedan parches esperando reinicio).
#   4. alpha-bot esta active y enabled (enabled = vuelve solo despues de un reinicio).
#   5. tools.ops.healthcheck --report da todo OK.
#   6. tools.ops.status corre (para comparar las carteras con las de antes).
#   7. El journal del bot no tiene errores desde que arranco el VPS (ultimas 2 h como mucho).
#
# Sale con codigo 0 solo si TODO dio OK. Si algo no se pudo comprobar, lo dice y sale
# con 1: un chequeo que no pudo mirar no cuenta como aprobado.
#
# Sin comillas dobles adentro de los comandos remotos a proposito: PowerShell 5.1 las
# rompe al pasarlas a un programa nativo (el bug del paso 5 del deploy, 10/09/2026).

param([int]$EsperarMinutos = 10)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$RAIZ = Split-Path -Parent $PSScriptRoot
$REMOTO = "/home/deploy/alpha_bot"

$envFile = Join-Path $RAIZ ".env"
if (-not (Test-Path $envFile)) { Write-Host "FALLA: no existe $envFile" -ForegroundColor Red; exit 1 }
$vpsHost = (Get-Content $envFile | Where-Object { $_ -match '^VPS_SSH_HOST=' } |
            Select-Object -First 1) -replace '^VPS_SSH_HOST=', ''
if ($vpsHost) { $vpsHost = $vpsHost.Trim().Trim('"').Trim("'") }
if (-not $vpsHost) { Write-Host "FALLA: falta VPS_SSH_HOST en .env" -ForegroundColor Red; exit 1 }

$fallas = New-Object System.Collections.ArrayList
function Anotar-Resultado($ok, $texto) {
    if ($ok) { Write-Host "  OK     $texto" -ForegroundColor Green }
    else     { Write-Host "  FALLA  $texto" -ForegroundColor Red; [void]$fallas.Add($texto) }
}
function Correr-Remoto($cmd) {
    ssh -o BatchMode=yes -o ConnectTimeout=15 $vpsHost $cmd
}

Write-Host ""
Write-Host "Verificacion del VPS despues del reinicio" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan

# --- 1. SSH -------------------------------------------------------------------
Write-Host ""
Write-Host "[1/7] Esperando que el VPS conteste por SSH (hasta $EsperarMinutos min)..." -ForegroundColor Cyan
$inicio = Get-Date
$conecta = $false
while (((Get-Date) - $inicio).TotalMinutes -lt $EsperarMinutos) {
    ssh -o BatchMode=yes -o ConnectTimeout=10 $vpsHost 'true' 2>$null
    if ($LASTEXITCODE -eq 0) { $conecta = $true; break }
    Start-Sleep -Seconds 10
}
$espera = [int]((Get-Date) - $inicio).TotalSeconds
Anotar-Resultado $conecta "SSH contesta (espere $espera s)"
if (-not $conecta) {
    Write-Host ""
    Write-Host "FALLA: el VPS no contesta por SSH. Si lo apagaste, prendelo desde el panel de" -ForegroundColor Red
    Write-Host "DigitalOcean (Power > Turn on). No se pudo comprobar nada mas." -ForegroundColor Red
    exit 1
}

# --- 2 y 3. Kernel y reboot-required --------------------------------------------
Write-Host ""
Write-Host "[2/7] Kernel y parches pendientes..." -ForegroundColor Cyan
$datos = Correr-Remoto 'echo CORRE=$(uname -r); echo NUEVO=$(ls /boot | grep ^vmlinuz- | sed s/^vmlinuz-// | sort -V | tail -n 1); echo ARRIBA=$(cut -d. -f1 /proc/uptime); echo DESDE=$(uptime -s); echo SWAP=$(swapon --noheadings --show=SIZE | head -n 1); if test -e /var/run/reboot-required; then echo PENDIENTE=si; else echo PENDIENTE=no; fi'
$v = @{}
foreach ($l in $datos) { if ($l -match '^(\w+)=(.*)$') { $v[$Matches[1]] = $Matches[2].Trim() } }
if (-not $v.ContainsKey("CORRE") -or -not $v["NUEVO"] -or -not $v.ContainsKey("PENDIENTE")) {
    Anotar-Resultado $false "no se pudo leer el kernel ni /var/run/reboot-required"
} else {
    $arriba = [TimeSpan]::FromSeconds([int]$v["ARRIBA"])
    $hace = if ($arriba.TotalHours -lt 2) { "$([int]$arriba.TotalMinutes) min" } else { "$($arriba.Days) d $($arriba.Hours) h" }
    Write-Host "         prendido desde $($v['DESDE']) UTC (hace $hace)" -ForegroundColor DarkGray
    Anotar-Resultado ($v["CORRE"] -eq $v["NUEVO"]) "kernel: corre $($v['CORRE']), el mas nuevo instalado es $($v['NUEVO'])"
    # El swap (2 GB, 09/09/2026) tiene que volver solo: sin el, el VPS vuelve a los OOM de agosto.
    Anotar-Resultado ([bool]$v["SWAP"]) "swap activo: $(if ($v['SWAP']) { $v['SWAP'] } else { 'NINGUNO' })"
    Write-Host ""
    Write-Host "[3/7] Parches esperando reinicio..." -ForegroundColor Cyan
    Anotar-Resultado ($v["PENDIENTE"] -eq "no") "/var/run/reboot-required: $(if ($v['PENDIENTE'] -eq 'no') { 'ya no existe' } else { 'TODAVIA EXISTE' })"
}

# --- 4. Servicio ----------------------------------------------------------------
Write-Host ""
Write-Host "[4/7] Servicio alpha-bot..." -ForegroundColor Cyan
$activo = "$(Correr-Remoto 'systemctl is-active alpha-bot')".Trim()
$habilitado = "$(Correr-Remoto 'systemctl is-enabled alpha-bot')".Trim()
Anotar-Resultado ($activo -eq "active") "systemctl is-active = $activo"
Anotar-Resultado ($habilitado -eq "enabled") "systemctl is-enabled = $habilitado"

# --- 5. Healthcheck -------------------------------------------------------------
Write-Host ""
Write-Host "[5/7] Healthcheck..." -ForegroundColor Cyan
Correr-Remoto "cd $REMOTO && .venv/bin/python -m tools.ops.healthcheck --report"
Anotar-Resultado ($LASTEXITCODE -eq 0) "tools.ops.healthcheck --report (codigo $LASTEXITCODE)"

# --- 6. Status ------------------------------------------------------------------
Write-Host ""
Write-Host "[6/7] Estado de las carteras (comparalo con el de antes del reinicio)..." -ForegroundColor Cyan
Correr-Remoto "cd $REMOTO && .venv/bin/python -m tools.ops.status"
Anotar-Resultado ($LASTEXITCODE -eq 0) "tools.ops.status corrio (codigo $LASTEXITCODE)"

# --- 7. Journal -----------------------------------------------------------------
Write-Host ""
Write-Host "[7/7] Errores en el log del bot desde que arranco el VPS (ultimas 2 h)..." -ForegroundColor Cyan
$errores = Correr-Remoto "sudo -n journalctl -u alpha-bot -b --since '2 hours ago' -p err --no-pager -q"
$codigoJournal = $LASTEXITCODE
$errores = @($errores | Where-Object { "$_".Trim() -ne "" })
if ($codigoJournal -ne 0) {
    Anotar-Resultado $false "no se pudo leer el journal (codigo $codigoJournal)"
} else {
    if ($errores.Count -gt 0) { $errores | Select-Object -Last 20 | ForEach-Object { Write-Host "         $_" -ForegroundColor Yellow } }
    Anotar-Resultado ($errores.Count -eq 0) "journal: $($errores.Count) linea(s) de error"
}

# --- Veredicto ------------------------------------------------------------------
Write-Host ""
Write-Host "==========================================" -ForegroundColor Cyan
if ($fallas.Count -eq 0) {
    Write-Host "TODO OK: el VPS corre los parches nuevos y el bot volvio solo." -ForegroundColor Green
    exit 0
}
Write-Host "FALLA: $($fallas.Count) punto(s) no dieron bien:" -ForegroundColor Red
$fallas | ForEach-Object { Write-Host "   - $_" -ForegroundColor Red }
Write-Host ""
Write-Host "Si lo unico que falla es el kernel o reboot-required, falta reiniciar el VPS:" -ForegroundColor Yellow
Write-Host "los pasos estan en docs\MANUAL.md, 'Reiniciar el VPS'." -ForegroundColor Yellow
exit 1
