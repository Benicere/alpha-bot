# Deploy al VPS, con red de seguridad.
#
# Uso:  powershell -ExecutionPolicy Bypass -File "scripts\deploy_vps.ps1"
#       (o doble clic en scripts\deploy_vps.bat)
#       Agregar -DryRun para ver que haria sin tocar nada.
#
# Por que existe (09/09/2026): el deploy era `scp -r src/` a mano seguido de un
# `systemctl restart`. Eso tiene tres problemas que solo aparecen el dia malo:
#   1. Nada verifica que los tests pasen ANTES de subir codigo roto.
#   2. No hay copia de lo que habia, asi que volver atras es imposible.
#   3. Nadie chequea que el bot HAYA ARRANCADO despues del restart. Un deploy
#      que rompe el import deja el servicio muerto y el operador se entera
#      cuando extrania los mensajes de Telegram.
#
# Este script hace las siete cosas en orden y ABORTA en la primera que falle:
#   tests -> backup remoto -> subir -> verificar -> restart -> arranque -> resumen
#
# Es idempotente y seguro de correr dos veces. Si algo sale mal despues de
# subir, imprime el comando exacto de rollback.

param([switch]$DryRun)

$ErrorActionPreference = "Stop"
$RAIZ = Split-Path -Parent $PSScriptRoot
$REMOTO = "/home/deploy/alpha_bot"
$SELLO = Get-Date -Format "yyyyMMdd_HHmmss"

function Paso($n, $texto) { Write-Host "`n[$n/7] $texto" -ForegroundColor Cyan }
function Bien($texto)     { Write-Host "      OK  $texto" -ForegroundColor Green }
function Mal($texto)      { Write-Host "      $texto" -ForegroundColor Red }

# --- host del VPS desde .env (la IP no queda en el repo) --------------------
$envFile = Join-Path $RAIZ ".env"
if (-not (Test-Path $envFile)) { Write-Error "No existe $envFile"; exit 1 }
$vpsHost = (Get-Content $envFile | Where-Object { $_ -match '^VPS_SSH_HOST=' } |
            Select-Object -First 1) -replace '^VPS_SSH_HOST=', ''
if (-not $vpsHost) { Write-Error "Falta VPS_SSH_HOST en .env"; exit 1 }

Write-Host "======================================================================"
Write-Host "  DEPLOY AL VPS  ->  $vpsHost"
if ($DryRun) { Write-Host "  MODO PRUEBA: no se toca nada" -ForegroundColor Yellow }
Write-Host "======================================================================"

# --- 1. Tests -------------------------------------------------------------
# Antes de subir, no despues. Subir codigo que no pasa los tests y despues
# arreglarlo en caliente es como se rompen los sistemas que funcionaban.
Paso 1 "Corriendo la suite de tests..."
$py = Join-Path $RAIZ ".venv\Scripts\python.exe"
$salida = & $py -m pytest -q --no-header 2>&1 | Select-Object -Last 3
if ($LASTEXITCODE -ne 0) {
    Mal "HAY TESTS QUE FALLAN. No se sube nada."
    $salida | ForEach-Object { Write-Host "      $_" }
    exit 1
}
Bien ($salida -join " ").Trim()

# --- 2. Estado de git -----------------------------------------------------
# Un deploy de codigo sin commitear no se puede reproducir ni revertir: si algo
# falla, no hay a que volver. Avisa, pero deja seguir (a veces urge).
Paso 2 "Verificando git..."
$sucio = git -C $RAIZ status --porcelain
if ($sucio) {
    Mal "Hay cambios SIN COMMITEAR. Este deploy no va a ser reproducible:"
    $sucio | Select-Object -First 5 | ForEach-Object { Write-Host "      $_" }
    $r = Read-Host "      Seguir igual? (s/N)"
    if ($r -ne "s") { exit 1 }
} else {
    Bien ("commit " + (git -C $RAIZ rev-parse --short HEAD))
}

# --- 3. Backup de lo que hay alla -----------------------------------------
# Sin esto no hay rollback posible. Pesa poco y se borra solo (7 dias).
Paso 3 "Copiando el codigo actual del VPS (para poder volver atras)..."
if (-not $DryRun) {
    ssh $vpsHost "cp -r $REMOTO/src $REMOTO/.backup_src_$SELLO && cp -r $REMOTO/config $REMOTO/.backup_config_$SELLO && find $REMOTO -maxdepth 1 -name '.backup_*' -mtime +7 -exec rm -rf {} + 2>/dev/null; true"
    if ($LASTEXITCODE -ne 0) { Mal "No se pudo respaldar. Se aborta."; exit 1 }
    Bien ".backup_src_$SELLO"
} else { Bien "(prueba) se respaldaria en .backup_src_$SELLO" }

# --- 4. Subir -------------------------------------------------------------
Paso 4 "Subiendo src/, config/ y tools/ops/..."
if (-not $DryRun) {
    scp -q -r "$RAIZ/src" "${vpsHost}:$REMOTO/"
    if ($LASTEXITCODE -ne 0) { Mal "Fallo el scp de src/"; exit 1 }
    # El glob va DENTRO de las comillas y con barras NORMALES (10/09/2026).
    # Dos formas de romperlo, las dos vistas el mismo dia:
    #   "$RAIZ\config\*.yaml"  -> scp no expande backslashes: falla desde bash
    #   "$RAIZ/config/"*.yaml   -> PowerShell lo parte en DOS argumentos y scp
    #                              intenta subir el directorio entero
    # Un solo argumento entre comillas y con barras normales anda desde las dos
    # consolas. Un deploy que solo funciona desde una es uno que va a fallar el
    # dia que se lo llame desde otra.
    scp -q "$RAIZ/config/*.yaml" "${vpsHost}:$REMOTO/config/"
    if ($LASTEXITCODE -ne 0) { Mal "Fallo el scp de config/"; exit 1 }
    # tools/ops/ corre por cron en el VPS (healthcheck). Antes quedaba afuera y
    # habia que acordarse de subirlo a mano: el 10/09/2026 el healthcheck del VPS
    # estuvo por quedar viejo contra un src/ nuevo. Va junto con el codigo.
    scp -q "$RAIZ/tools/ops/*.py" "${vpsHost}:$REMOTO/tools/ops/"
    if ($LASTEXITCODE -ne 0) { Mal "Fallo el scp de tools/ops/"; exit 1 }
    # Las migraciones tambien (16/11/2026). Antes no se subian: el 02/11 la base
    # del VPS tenia aplicada una migracion cuyo archivo no estaba, y alembic
    # fallaba. Se suben y se aplican en el paso 5, antes del restart.
    scp -q "$RAIZ/migrations/versions/*.py" "${vpsHost}:$REMOTO/migrations/versions/"
    if ($LASTEXITCODE -ne 0) { Mal "Fallo el scp de migrations/versions/"; exit 1 }
    Bien "src/, config/*.yaml, tools/ops/*.py y migrations/versions/*.py subidos"
} else { Bien "(prueba) se subiria src/, config/*.yaml, tools/ops/*.py y migrations/versions/*.py" }

# --- 5. Que el codigo subido al menos IMPORTE -----------------------------
# Chequeo barato que ataja el error mas comun de un deploy: un import roto.
# Se hace ANTES del restart, cuando volver atras todavia es gratis.
Paso 5 "Verificando que el codigo subido importe, y migrando la base..."
if (-not $DryRun) {
    # Sin comillas DENTRO del -c a proposito: PowerShell traduce \" a " y esas
    # comillas rompen el string en el shell remoto (paso 5 fallaba SIEMPRE con
    # SyntaxError, 10/09/2026). El exit code del import ya dice todo lo que hace
    # falta saber; no se necesita imprimir nada.
    ssh $vpsHost "cd $REMOTO && .venv/bin/python -c 'import src.main, src.llm_main, src.llm_trader.ciclo, src.llm_trader.loop, src.llm_trader.cerebro, src.llm_trader.mercado, src.llm_trader.vigia, src.trend_main, src.utils.metricas, tools.ops.healthcheck, tools.ops.status, tools.ops.resumen_semanal, tools.ops.revisar_condiciones'"
    if ($LASTEXITCODE -ne 0) {
        Mal "EL CODIGO SUBIDO NO IMPORTA. El bot viejo sigue corriendo (no se reinicio)."
        Mal "Rollback:  ssh $vpsHost `"rm -rf $REMOTO/src && mv $REMOTO/.backup_src_$SELLO $REMOTO/src`""
        exit 1
    }
    Bien "el codigo nuevo importa"
    # Migraciones pendientes, con el bot viejo todavia corriendo: las del
    # proyecto solo agregan tablas o columnas, asi que el codigo viejo no se
    # entera. Si falla, no se reinicia: el codigo nuevo podria pedir una tabla
    # que no existe.
    ssh $vpsHost "cd $REMOTO && .venv/bin/python -m alembic upgrade head"
    if ($LASTEXITCODE -ne 0) {
        Mal "FALLO alembic upgrade. El bot viejo sigue corriendo (no se reinicio)."
        Mal "Rollback:  ssh $vpsHost `"rm -rf $REMOTO/src && mv $REMOTO/.backup_src_$SELLO $REMOTO/src`""
        exit 1
    }
    Bien "migraciones al dia"
} else { Bien "(prueba) se verificarian los imports y se aplicarian las migraciones" }

# --- 6. Reiniciar ---------------------------------------------------------
Paso 6 "Reiniciando el servicio..."
if (-not $DryRun) {
    ssh $vpsHost "sudo systemctl restart alpha-bot"
    if ($LASTEXITCODE -ne 0) { Mal "Fallo el restart"; exit 1 }
    Start-Sleep -Seconds 12   # que termine de levantar antes de preguntarle
    Bien "reiniciado"
} else { Bien "(prueba) se reiniciaria alpha-bot" }

# --- 7. Que haya arrancado de verdad --------------------------------------
# `systemctl restart` devuelve 0 aunque el proceso muera un segundo despues.
# Lo unico que cuenta es que siga vivo y que el log diga que arranco.
Paso 7 "Verificando que arranco..."
if (-not $DryRun) {
    $activo = ssh $vpsHost "systemctl is-active alpha-bot"
    if ($activo.Trim() -ne "active") {
        Mal "EL BOT NO ESTA ACTIVO tras el deploy (estado: $activo)"
        Mal "Rollback:  ssh $vpsHost `"rm -rf $REMOTO/src && mv $REMOTO/.backup_src_$SELLO $REMOTO/src && sudo systemctl restart alpha-bot`""
        exit 1
    }
    Bien "servicio activo"
    ssh $vpsHost "sudo journalctl -u alpha-bot -n 6 --no-pager | tail -4"
} else { Bien "(prueba) se verificaria el arranque" }

Write-Host "`n======================================================================"
Write-Host "  DEPLOY OK" -ForegroundColor Green
Write-Host "  Estado:   .venv/Scripts/python.exe -m tools.ops.status"
Write-Host "  Rollback: ssh $vpsHost `"rm -rf $REMOTO/src && mv $REMOTO/.backup_src_$SELLO $REMOTO/src && sudo systemctl restart alpha-bot`""
Write-Host "======================================================================"
