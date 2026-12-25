# Carga el token de Telegram en el VPS, reinicia el bot si hace falta y manda un
# mensaje de prueba.
#
# Uso:  1. Telegram -> @BotFather -> /revoke -> elegir el bot -> copiar el token nuevo.
#       2. En el .env de ESTA PC (carpeta del proyecto) reemplaza la linea:
#             TELEGRAM_BOT_TOKEN=123456789:AA...
#       3. Doble clic en scripts\cargar_token_telegram.bat
#
# Que hace, en orden, y frena en el primer paso que falle:
#   [1/5] lee el token del .env de la PC y mira que tenga forma de token;
#   [2/5] le pregunta a Telegram (getMe) si lo acepta. Si no, no toca el VPS;
#   [3/5] entra al VPS y compara: si el .env de alla ya tiene este mismo token,
#         no escribe nada. El token nunca viaja para compararlo: se comparan sus
#         huellas (sha256);
#   [4/5] lo escribe en el .env del VPS: reemplaza SOLO la linea
#         TELEGRAM_BOT_TOKEN=, deja las demas y los permisos en 600;
#   [5/5] reinicia el bot y espera a que diga que Telegram anda, y desde el VPS
#         (con el token que quedo escrito alla) te manda un mensaje de prueba.
#
# Por que reinicia: el bot lee TELEGRAM_BOT_TOKEN UNA sola vez, al arrancar
# (src/llm_main.py arma el TelegramNotifier en el arranque). A diferencia de la
# clave de DeepSeek, que la relee cada 15 minutos, el token nuevo no se usa hasta
# reiniciar. El healthcheck y el resumen semanal son procesos aparte: lo toman
# solos en su proxima corrida. Se reinicia si se escribio el token o si el .env
# del VPS cambio despues de que arranco el bot (no se sabe que token tiene cargado).
# Entre las 16:00 y las 17:30 de Nueva York no reinicia (el bot decide a las 16:30):
# sale sin tocar nada y te dice a que hora volver a correrlo.
#
# El token viaja por la entrada estandar de ssh, NO como argumento: un argumento
# queda visible en la lista de procesos del VPS mientras corre. Nunca se imprime.
#
# -Probar hace todo salvo escribir, reiniciar y mandar el mensaje (en vez de
# mandarlo, comprueba con getChat que el bot pueda escribirte).
# -EnvLocal y -ArchivoRemoto existen para probarlo contra archivos de prueba; con
# un -ArchivoRemoto que no es el .env del bot, no reinicia ni manda mensaje.

param(
    [string]$EnvLocal = "",
    [string]$ArchivoRemoto = "/home/deploy/alpha_bot/.env",
    [switch]$Probar
)

$ErrorActionPreference = "Stop"
$RAIZ = Split-Path -Parent $PSScriptRoot
$ENV_DEL_BOT = "/home/deploy/alpha_bot/.env"
$esElDelBot = ($ArchivoRemoto -eq $ENV_DEL_BOT)
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$token = ""
function Fallar([string]$mensaje) {
    if ($token) { $mensaje = $mensaje.Replace($token, "<token>") }
    Write-Host ""
    Write-Host "NO SE PUDO: $mensaje" -ForegroundColor Red
    exit 1
}

# Sin comillas dobles en los comandos remotos a proposito: PowerShell 5.1 las rompe
# al pasarlas a un programa nativo (el bug del paso 5 del deploy, 10/09/2026).
# El tr -cd deja SOLO los caracteres que puede tener un token: PowerShell le pega
# un BOM adelante y un \r atras (medido el 02/11/2026 con la clave de DeepSeek).
$FILTRO = "tr -cd 'A-Za-z0-9:_-'"

# --- [1/5] el token del .env de esta PC -------------------------------------------
$envFile = if ($EnvLocal) { $EnvLocal } else { Join-Path $RAIZ ".env" }
if (-not (Test-Path $envFile)) { Fallar "no existe $envFile" }
$lineas = Get-Content $envFile
$vpsHost = ($lineas | Where-Object { $_ -match '^VPS_SSH_HOST=' } |
            Select-Object -First 1) -replace '^VPS_SSH_HOST=', ''
if ($vpsHost) { $vpsHost = $vpsHost.Trim() }
if (-not $vpsHost) { Fallar "falta VPS_SSH_HOST en $envFile" }

$token = ($lineas | Where-Object { $_ -match '^TELEGRAM_BOT_TOKEN=' } |
          Select-Object -First 1) -replace '^TELEGRAM_BOT_TOKEN=', ''
if ($token) { $token = $token.Trim().Trim('"').Trim("'").Trim() }
if (-not $token) {
    Fallar ("no hay TELEGRAM_BOT_TOKEN en $envFile. Agrega una linea asi (con tu token):" +
            "`n    TELEGRAM_BOT_TOKEN=123456789:AA...")
}
if ($token -notmatch '^\d{5,}:[A-Za-z0-9_-]{30,}$') {
    Fallar ("lo que hay en TELEGRAM_BOT_TOKEN no tiene forma de token (numeros, dos puntos y" +
            " una tira larga). Copialo de nuevo de @BotFather, entero y sin espacios.")
}
$final = $token.Substring($token.Length - 4)
Write-Host "[1/5] Token leido del .env de esta PC (termina en ...$final)" -ForegroundColor Cyan

# --- [2/5] Telegram lo acepta? ----------------------------------------------------
Write-Host "[2/5] Preguntandole a Telegram si lo acepta..." -ForegroundColor Cyan
try {
    $yo = Invoke-RestMethod -Method Get -TimeoutSec 20 -Uri "https://api.telegram.org/bot$token/getMe"
} catch {
    $detalle = "$($_.Exception.Message)"
    if ($detalle -match '401|404') {
        Fallar ("Telegram NO acepta este token ($detalle). Si lo acabas de revocar, el viejo ya" +
                " no sirve: copia el NUEVO que te dio @BotFather. No se toco el VPS.")
    }
    Fallar "no se pudo hablar con Telegram desde esta PC ($detalle). No se toco el VPS."
}
if (-not $yo.ok) { Fallar "Telegram respondio sin ok a getMe. No se toco el VPS." }
Write-Host "      OK: Telegram lo acepta, es el bot @$($yo.result.username)" -ForegroundColor Green

# --- [3/5] como esta el VPS -------------------------------------------------------
Write-Host "[3/5] Mirando el .env del VPS..." -ForegroundColor Cyan
$sha = [System.Security.Cryptography.SHA256]::Create()
$huella = ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($token)) |
           ForEach-Object { $_.ToString("x2") }) -join ""

# Devuelve: huella_del_token_alla  lineas_chat_id  modificado_epoch  bot_arranco_epoch  estado
$cmd = @'
f=ARCHIVO; test -f $f || { echo NOEXISTE; exit 3; }; h=$(grep '^TELEGRAM_BOT_TOKEN=' $f | head -1 | cut -d= -f2- | FILTRO | sha256sum | cut -c1-64); c=$(grep -c '^TELEGRAM_CHAT_ID=' $f); m=$(stat -c %Y $f); p=$(systemctl show -p MainPID --value alpha-bot); u=$(ps -o etimes= -p $p 2>/dev/null | tr -d ' '); n=$(date +%s); echo $h $c $m $((n-${u:-0})) $(systemctl is-active alpha-bot)
'@ -creplace 'ARCHIVO', $ArchivoRemoto -creplace 'FILTRO', $FILTRO
$resp = ssh -o BatchMode=yes -o ConnectTimeout=15 $vpsHost $cmd
if ("$resp" -match 'NOEXISTE') { Fallar "no existe $ArchivoRemoto en el VPS" }
$campos = "$resp".Trim() -split '\s+'
if ($LASTEXITCODE -ne 0 -or $campos.Count -ne 5) {
    Fallar "no se pudo entrar al VPS por ssh ($vpsHost) o respondio raro. Proba: ssh $vpsHost"
}
$huellaAlla, $chatIds, $modificado, $arranco, $estado = $campos
if ($chatIds -ne "1") {
    Fallar "el .env del VPS tiene $chatIds lineas TELEGRAM_CHAT_ID (tiene que haber 1). No se toco nada."
}
$hayQueEscribir = ($huellaAlla -ne $huella)
$hayQueReiniciar = $esElDelBot -and ($hayQueEscribir -or ([long]$modificado -gt [long]$arranco) -or ($estado -ne "active"))
if ($hayQueEscribir) {
    Write-Host "      El VPS tiene otro token: hay que reemplazarlo." -ForegroundColor Yellow
} else {
    Write-Host "      El VPS ya tiene este mismo token: no hace falta escribir nada." -ForegroundColor Green
}
if ($hayQueReiniciar) {
    Write-Host "      El bot ($estado) tiene que reiniciarse para tomarlo (lo lee solo al arrancar)." -ForegroundColor Yellow
} elseif ($esElDelBot) {
    Write-Host "      El bot ($estado) arranco despues del ultimo cambio del .env: ya lo tiene cargado." -ForegroundColor Green
}

# No reiniciar cerca de la decision diaria (16:30 de Nueva York). Se chequea ANTES
# de escribir: escribir sin reiniciar dejaria el bot con el token viejo.
$ny = [TimeZoneInfo]::FindSystemTimeZoneById("Eastern Standard Time")
$ahoraNy = [TimeZoneInfo]::ConvertTimeFromUtc([DateTime]::UtcNow, $ny)
$enVentana = ($ahoraNy.TimeOfDay -ge [TimeSpan]::FromHours(16)) -and
             ($ahoraNy.TimeOfDay -lt [TimeSpan]::FromHours(17.5))
if ($hayQueReiniciar -and $enVentana -and -not $Probar) {
    $volver = [TimeZoneInfo]::ConvertTime($ahoraNy.Date.AddHours(17.5), $ny, [TimeZoneInfo]::Local)
    Fallar (("son las {0:HH:mm} de Nueva York y el bot decide a las 16:30: no se reinicia entre" +
             " las 16:00 y las 17:30 de alla. No se toco nada. Volve a correrlo despues de las" +
             " {1:HH:mm} de esta PC.") -f $ahoraNy, $volver)
}

if ($Probar) {
    Write-Host "[4/5] -Probar: no se escribe nada en el VPS." -ForegroundColor DarkGray
    Write-Host "[5/5] -Probar: no se reinicia. Comprobando que el token del VPS pueda escribirte..." -ForegroundColor DarkGray
}

# --- [4/5] escribir el token en el VPS --------------------------------------------
if (-not $Probar) {
    if ($hayQueEscribir) {
        Write-Host "[4/5] Escribiendo el token en $ArchivoRemoto ..." -ForegroundColor Cyan
        # umask 077: el archivo temporal nace con permisos 600, no hay un instante en
        # que otro usuario del VPS pueda leer el token. Devuelve:
        # lineas_token permisos huella otras_lineas_antes otras_lineas_despues
        $cmd = @'
umask 077; read -r k; k=$(printf %s $k | FILTRO); f=ARCHIVO; [ ${#k} -gt 30 ] || exit 4; a=$(grep -vc '^TELEGRAM_BOT_TOKEN=' $f); grep -v '^TELEGRAM_BOT_TOKEN=' $f > $f.tmp; printf 'TELEGRAM_BOT_TOKEN=%s\n' $k >> $f.tmp; chmod 600 $f.tmp; mv $f.tmp $f; echo $(grep -c '^TELEGRAM_BOT_TOKEN=' $f) $(stat -c %a $f) $(grep '^TELEGRAM_BOT_TOKEN=' $f | cut -d= -f2- | FILTRO | sha256sum | cut -c1-64) $a $(grep -vc '^TELEGRAM_BOT_TOKEN=' $f)
'@ -creplace 'ARCHIVO', $ArchivoRemoto -creplace 'FILTRO', $FILTRO
        $resp = $token | ssh -o BatchMode=yes -o ConnectTimeout=15 $vpsHost $cmd
        $campos = "$resp".Trim() -split '\s+'
        if ($LASTEXITCODE -ne 0 -or $campos.Count -ne 5) {
            Fallar "no se pudo escribir el token en el VPS (respuesta: $resp)."
        }
        $n, $permisos, $huellaNueva, $antes, $despues = $campos
        if ($n -ne "1") { Fallar "en el VPS quedaron $n lineas TELEGRAM_BOT_TOKEN (tiene que haber 1)." }
        if ($permisos -ne "600") { Fallar "el .env del VPS quedo con permisos $permisos (tienen que ser 600)." }
        if ($huellaNueva -ne $huella) { Fallar "el token llego distinto al VPS (la huella no coincide)." }
        if ($antes -ne $despues) { Fallar "el .env del VPS tenia $antes lineas aparte del token y quedo con $despues." }
        Write-Host "      OK: una sola linea TELEGRAM_BOT_TOKEN, permisos 600, las otras $despues lineas intactas" -ForegroundColor Green
    } else {
        Write-Host "[4/5] Nada que escribir." -ForegroundColor Green
    }

    if (-not $esElDelBot) {
        Write-Host "[5/5] $ArchivoRemoto no es el .env del bot: no se reinicia ni se manda mensaje." -ForegroundColor DarkGray
        exit 0
    }

    # --- [5/5] reiniciar y confirmar ----------------------------------------------
    if ($hayQueReiniciar) {
        Write-Host "[5/5] Reiniciando el bot (hasta 90 segundos)..." -ForegroundColor Cyan
        # Se espera la linea con la que el bot dice si su mensaje de arranque salio.
        # Devuelve: estado  lineas_ok  lineas_fallo
        $cmd = @'
t=$(date +%s); sudo -n systemctl restart alpha-bot || { echo NOREINICIO; exit 5; }; for i in $(seq 1 18); do sleep 5; ok=$(sudo -n journalctl -u alpha-bot --since @$t --no-pager -q -o cat | grep -c 'Telegram notifications enabled'); mal=$(sudo -n journalctl -u alpha-bot --since @$t --no-pager -q -o cat | grep -c 'Telegram test message failed'); [ $ok -gt 0 ] && break; [ $mal -gt 0 ] && break; done; echo $(systemctl is-active alpha-bot) $ok $mal
'@
        $resp = ssh -o BatchMode=yes -o ConnectTimeout=15 $vpsHost $cmd
        if ("$resp" -match 'NOREINICIO') { Fallar "el VPS no dejo reiniciar el bot (sudo systemctl restart alpha-bot)." }
        $campos = "$resp".Trim() -split '\s+'
        if ($LASTEXITCODE -ne 0 -or $campos.Count -ne 3) { Fallar "no se pudo confirmar el reinicio (respuesta: $resp)." }
        $estado, $ok, $mal = $campos
        if ($estado -ne "active") {
            Fallar "el bot quedo '$estado' despues de reiniciar. Mira: ssh $vpsHost, y ahi journalctl -u alpha-bot -n 50"
        }
        if ([int]$mal -gt 0) { Fallar "el bot arranco, pero dice que su mensaje de Telegram NO salio (token o chat_id)." }
        if ([int]$ok -eq 0) { Fallar "el bot quedo active, pero en 90 segundos no dijo si Telegram anda." }
        Write-Host "      OK: el bot quedo active y su aviso de arranque salio por Telegram" -ForegroundColor Green
    } else {
        Write-Host "[5/5] No hace falta reiniciar." -ForegroundColor Green
    }
} elseif (-not $esElDelBot) {
    exit 0
}

# --- mensaje de prueba, mandado DESDE el VPS con lo que quedo escrito alla --------
# Va por la entrada estandar de python (no como argumento) por la misma razon que el
# token. El script lee el token del .env del VPS: prueba lo que quedo alla, no lo de aca.
$modo = if ($Probar) { "probar" } else { "mandar" }
$texto = if ($hayQueEscribir) { "token nuevo cargado" } else { "token verificado (era el mismo)" }
$py = @'
import json, sys, urllib.error, urllib.parse, urllib.request
from dotenv import dotenv_values
v = dotenv_values("ARCHIVO")
t = (v.get("TELEGRAM_BOT_TOKEN") or "").strip()
c = (v.get("TELEGRAM_CHAT_ID") or "").strip()
def api(metodo, **datos):
    pedido = urllib.request.Request("https://api.telegram.org/bot%s/%s" % (t, metodo),
                                    data=urllib.parse.urlencode(datos).encode())
    try:
        with urllib.request.urlopen(pedido, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except Exception:
            return {"ok": False, "description": "HTTP %s" % e.code}
    except Exception as e:
        return {"ok": False, "description": str(e)}
if "MODO" == "probar":
    r = api("getChat", chat_id=c)
else:
    r = api("sendMessage", chat_id=c,
            text=chr(0x2705) + " Alpha Bot: TEXTO. Si ves esto, las alertas del VPS te llegan.")
d = str(r.get("description", ""))
for secreto, tapa in ((t, "<token>"), (c, "<chat>")):
    if secreto:
        d = d.replace(secreto, tapa)
print("OK" if r.get("ok") else "FALLO " + d)
sys.exit(0 if r.get("ok") else 1)
'@ -creplace 'ARCHIVO', $ArchivoRemoto -creplace 'MODO', $modo -creplace 'TEXTO', $texto
$resp = $py | ssh -o BatchMode=yes -o ConnectTimeout=15 $vpsHost "cd /home/deploy/alpha_bot && .venv/bin/python -"
if ($LASTEXITCODE -ne 0 -or "$resp".Trim() -ne "OK") {
    Fallar "desde el VPS no se pudo hablar con tu chat de Telegram ($resp)."
}
if ($Probar) {
    Write-Host "      OK: el token que hay en el VPS puede escribirte (getChat). No se mando nada." -ForegroundColor Green
    Write-Host ""
    Write-Host "Prueba terminada sin cambios. Para cargarlo de verdad, corre el .bat sin -Probar." -ForegroundColor Green
} else {
    Write-Host "      OK: te mande un mensaje de prueba desde el VPS ('$texto')." -ForegroundColor Green
    Write-Host ""
    Write-Host "Listo. Fijate en Telegram que te haya llegado el mensaje." -ForegroundColor Green
}
exit 0
