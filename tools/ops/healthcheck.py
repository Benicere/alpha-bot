"""
Healthcheck del bot: chequea freshness de tablas, proceso, errores recientes.

Diseñado para correr desde cron en el VPS cada hora. Cuando detecta un problema,
manda alerta por Telegram. Para evitar spam, recuerda en DB qué alertas ya
disparó en las últimas 12h y no las repite.

Por qué existe:
El 27/05/2026 detectamos que el collector estuvo parcialmente roto 42 días
sin que nadie se diera cuenta. systemctl decía "active" pero 4 de los 5 sub-loops
estaban muertos. Este script es la respuesta a "¿cómo evitar que vuelva a pasar?".

Usage:
    .venv/bin/python -m tools.ops.healthcheck            # Chequeo normal con alertas
    .venv/bin/python -m tools.ops.healthcheck --report   # Solo imprime estado, no alerta

Cron sugerido (en el VPS, `crontab -e` del deploy):
    0 * * * * cd /home/deploy/alpha_bot && .venv/bin/python -m tools.ops.healthcheck >> logs/healthcheck.log 2>&1
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, UTC
from pathlib import Path

# Setup path para imports cuando se corre como -m tools.ops.healthcheck
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.utils.compat import patch_event_loop  # noqa: E402
patch_event_loop()

from src import db  # noqa: E402
from src.config import load_config  # noqa: E402
from src.utils.logging import setup_logging  # noqa: E402
from src.utils import metricas  # noqa: E402
from src.utils.telegram import TelegramNotifier  # noqa: E402
from tools.ops._common import (  # noqa: E402
    format_age,
    get_table_freshness,
)

log = logging.getLogger("alpha_bot.ops.healthcheck")


# -- Thresholds por tabla ----------------------------------------------------

# Maximo tiempo sin update permitido. Si la tabla esta atrasada mas que esto,
# alerta. Los valores son holgura sobre el ritmo esperado del collector.
TABLE_FRESHNESS_THRESHOLDS = {
    "funding_rates": timedelta(hours=12),   # Update cada 8h, holgura 4h.
    "open_interest": timedelta(minutes=30),  # Update cada 5min, holgura 25min.
    # 3h y no 2h (09/09/2026): midiendo 7 dias de produccion, el PEOR gap real
    # entre velas fue de 1,93h — el umbral viejo estaba a 4 minutos de disparar
    # una falsa alarma. Una alerta que salta sin que pase nada entrena a
    # ignorarla, y el dia que salte de verdad nadie la mira. Ver docs/slos.md.
    "candles":       timedelta(hours=3),     # Update cada 1h, peor caso real 1,93h.
}

# Cooldown entre alertas del mismo problema. 12h evita spam si una falla persiste.
ALERT_COOLDOWN = timedelta(hours=12)

# -- Umbrales de los SLOs (docs/slos.md) -------------------------------------

# Cada numero de aca sale de un incidente real o de una consecuencia medida, y
# la justificacion completa vive en docs/slos.md. Los que estan abajo son los
# que este script sabe verificar contra `slo_samples`, la tabla que llena
# src/utils/metricas.py.
#
# EL CRITERIO QUE MANDA SOBRE TODOS: una alerta que salta seguido entrena a
# ignorarla, y termina siendo peor que no tenerla. Por eso cada umbral pide
# ademas una VENTANA (un pico no alerta, un problema sostenido si) y un MINIMO
# DE MUESTRAS (sin eso, "1 error de 3 llamadas" es un 33% de fallas y una
# alerta boba).

# SLO-1: el bot decide todos los dias. 26h y no 36h (09/09/2026): midiendo 47
# decisiones reales en produccion, el PEOR intervalo fue de 24h 16s. Con 36h el
# bot puede perderse un dia entero antes de que alguien se entere, y el backtest
# dice que un dia de demora se come un cuarto del resultado anual. Las ~2h de
# margen cubren un reinicio o una demora del ciclo, no un dia perdido.
SLO_TREND_DECISION_H = 26

# SLO-3: la memoria no lleva al bot a que lo maten. 600 MB deja ~360 MB para
# PostgreSQL y el sistema en un VPS de 961. Se mira el PROMEDIO de 6 horas
# porque lo que mata es el consumo sostenido: un pico de un minuto lo absorbe
# el swap (2 GB desde el 09/09/2026), y alertar por eso seria ruido.
SLO_MEMORIA_MB = 600.0
SLO_MEMORIA_VENTANA_H = 6
SLO_MEMORIA_MIN_MUESTRAS = 3     # el loop toma una por hora

# Errores en el log. Se miran los de las ultimas horas, no las ultimas N lineas.
# Antes eran "10 errores en las ultimas 1000 lineas", y el bot escribe tan poco
# que 1000 lineas cubren un MES: el 10/09/2026 el chequeo decia "5 errores
# recientes" y los cinco eran de agosto. No alertaba de mas por casualidad —
# porque eran pocos—, pero el dia que alertara lo iba a hacer por errores
# viejos ya resueltos, que es la peor razon para despertar a alguien.
ERRORES_VENTANA_H = 6
ERRORES_MAXIMO = 10          # 10 en 6h es una racha; el historico real son ~5 por MES

# SLO-4: Binance responde. Menos del 5% de fallas en 24h. El minimo de llamadas
# existe porque con pocas muestras el porcentaje miente: 1 de 3 es 33% y no
# dice nada. Este es el UNICO de los cuatro umbrales que no esta calibrado
# contra un incidente propio (no hubo ninguno: 0 errores en 7 dias) --- es un
# valor de arranque y hay que revisarlo cuando existan datos de como falla
# Binance de verdad.
SLO_BINANCE_ERROR_PCT = 5.0
SLO_BINANCE_VENTANA_H = 24
SLO_BINANCE_MIN_LLAMADAS = 20


@dataclass
class Check:
    """Resultado de un chequeo individual."""
    key: str            # slug estable para tracking de alertas, p.ej. "stale_open_interest"
    ok: bool
    message: str        # mensaje legible (verde si ok, alerta si no)
    details: str = ""   # info extra (timestamps, conteos, etc.) para el log


async def check_table_freshness(table: str, threshold: timedelta) -> Check:
    """¿La tabla X tuvo INSERTS recientes? Delega en tools.ops._common."""
    freshness = await get_table_freshness(table)

    if freshness.is_empty:
        return Check(
            key=f"empty_{table}",
            ok=False,
            message=f"Tabla {table} está vacía",
            details="No hay registros — ¿collector nunca arrancó?",
        )

    age_human = freshness.age_human
    last_iso = freshness.last_insert.isoformat()

    if freshness.age > threshold:
        return Check(
            key=f"stale_{table}",
            ok=False,
            message=f"{table} desactualizada: último update hace {age_human}",
            details=f"Último: {last_iso} | Threshold: {format_age(threshold)}",
        )

    return Check(
        key=f"fresh_{table}",
        ok=True,
        message=f"{table}: ✓ último update hace {age_human}",
        details=f"Último: {last_iso}",
    )


async def check_process_alive() -> Check:
    """¿El servicio systemd del bot está corriendo?"""
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "alpha-bot"],
            capture_output=True, text=True, timeout=5,
        )
        status = result.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        return Check(
            key="systemctl_unavailable",
            ok=True,  # no es error del bot, no alertar
            message=f"No pude chequear systemd: {e}",
        )

    if status != "active":
        return Check(
            key="process_down",
            ok=False,
            message=f"alpha-bot.service NO está activo (estado: {status})",
            details="El bot está caído. Investigar con: sudo journalctl -u alpha-bot -n 50",
        )
    return Check(
        key="process_alive",
        ok=True,
        message="alpha-bot.service: ✓ active",
    )


def fecha_de_linea(linea: str) -> datetime | None:
    """
    La fecha de una linea del log, o None si no la tiene.

    El formato es "2026-09-10 07:32:52 | ERROR | ..." (ver src/utils/logging.py).
    OJO: `asctime` es hora LOCAL de la maquina, no UTC — por eso quien compara
    tiene que usar `datetime.now()` y no `datetime.now(UTC)`. En el VPS da igual
    (corre en UTC); en una PC con otro huso, no.

    Con el log en formato JSON ninguna linea parsea y el chequeo se saltea solo,
    que es lo correcto: mejor decir "no pude mirar" que contar cero y callarse.
    """
    try:
        return datetime.strptime(linea[:19], "%Y-%m-%d %H:%M:%S")
    except (ValueError, IndexError):
        return None


async def check_recent_errors(max_errores: int = ERRORES_MAXIMO,
                              ventana_h: int = ERRORES_VENTANA_H) -> Check:
    """
    ¿Hubo una racha de errores en las ultimas horas?

    Se cuenta por TIEMPO, no por cantidad de lineas. La version vieja miraba las
    ultimas 1000 lineas del log y este bot escribe tan poco que eso cubre un mes
    entero: informaba como "recientes" errores de hacia semanas.

    Las 2000 lineas del tail son el techo de lectura, no la ventana. Si hubiera
    tantos errores que no entren en 2000 lineas, el conteo se queda corto — y no
    importa, porque para entonces ya paso el umbral por varios cuerpos.
    """
    log_file = Path("/home/deploy/alpha_bot/logs/alpha_bot.log")
    if not log_file.exists():
        return Check(key="logfile_missing", ok=True, message="(log file no encontrado, skip)")

    try:
        tail = subprocess.run(
            ["tail", "-2000", str(log_file)],
            capture_output=True, text=True, timeout=5,
        )
    except Exception as e:
        return Check(key="log_grep_failed", ok=True, message=f"(no pude leer log: {e})")

    corte = datetime.now() - timedelta(hours=ventana_h)   # naive: asctime es local
    con_fecha = errores = 0
    for linea in tail.stdout.splitlines():
        cuando = fecha_de_linea(linea)
        if cuando is None:
            continue                       # continuacion de un traceback, o JSON
        con_fecha += 1
        if cuando >= corte and "| ERROR" in linea:
            errores += 1

    if con_fecha == 0:
        # Ni una linea con fecha reconocible. NO se devuelve "0 errores, todo
        # bien": eso seria aprobar sin haber mirado, y el chequeo dejaria de
        # vigilar sin que nadie se entere.
        return Check(key="log_sin_fechas", ok=True,
                     message="(log sin fechas reconocibles —¿formato json?—, skip)")

    if errores > max_errores:
        return Check(
            key="many_recent_errors",
            ok=False,
            message=f"Hay {errores} errores en las ultimas {ventana_h}h del log",
            details=f"tail -2000 {log_file} | grep '| ERROR'",
        )

    return Check(
        key="errors_ok",
        ok=True,
        message=f"Log con {errores} errores en las ultimas {ventana_h}h (ok)",
    )


async def check_funding_matches_official() -> Check:
    """
    Spot-check de CORRECCION (no solo freshness): el ultimo funding settled
    de BTC en la DB tiene que coincidir con la tasa oficial de Binance.

    Por que existe (10/06/2026): el collector estuvo ~2 meses guardando la
    PREDICCION del funding en vez de la tasa liquidada y ningun chequeo lo
    detecto — el freshness veia filas nuevas y daba OK. Este check compara
    VALORES contra la fuente oficial (1 request por corrida del cron). Si el
    bug reaparece en cualquier forma (valores errados o timestamps corridos),
    alerta en horas, no en meses.

    Fallos de red/API NO alertan (transitorios, no son un problema del bot).
    """
    import aiohttp

    row = await db.fetch_one(
        "SELECT timestamp, rate FROM funding_rates "
        "WHERE symbol = 'BTC/USDT:USDT' AND timestamp <= NOW() "
        "ORDER BY timestamp DESC LIMIT 1",
    )
    if not row:
        return Check(
            key="funding_spotcheck_nodata", ok=False,
            message="Sin funding settled de BTC en la DB (¿collector caido?)",
        )

    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(
                "https://fapi.binance.com/fapi/v1/fundingRate",
                params={"symbol": "BTCUSDT", "limit": 5},
            ) as resp:
                if resp.status != 200:
                    return Check(
                        key="funding_spotcheck_api", ok=True,
                        message=f"(spot-check funding: API oficial devolvio {resp.status}, skip)",
                    )
                official_rows = await resp.json()
    except Exception as e:
        return Check(
            key="funding_spotcheck_api", ok=True,
            message=f"(spot-check funding: sin acceso a la API oficial, skip: {e})",
        )

    # Matcheo por minuto: el fundingTime oficial trae jitter de milisegundos.
    ts_utc = row["timestamp"].astimezone(UTC)
    db_minute = int(round(ts_utc.timestamp() / 60.0))
    for item in official_rows:
        if int(round(int(item["fundingTime"]) / 60000.0)) == db_minute:
            official = float(item["fundingRate"])
            if abs(float(row["rate"]) - official) <= 1e-9:
                return Check(
                    key="funding_spotcheck_ok", ok=True,
                    message=f"funding BTC en DB == oficial ({ts_utc:%Y-%m-%d %H:%M} UTC)",
                )
            return Check(
                key="funding_value_mismatch", ok=False,
                message=(
                    f"Funding BTC en DB ({float(row['rate']):.8f}) != oficial "
                    f"({official:.8f}) para {ts_utc:%Y-%m-%d %H:%M} UTC"
                ),
                details="El collector esta guardando valores errados — revisar src/collector/funding.py",
            )

    return Check(
        key="funding_ts_mismatch", ok=False,
        message=(
            f"El ultimo funding de BTC en DB ({ts_utc:%Y-%m-%d %H:%M} UTC) "
            "no coincide con ningun settlement oficial reciente"
        ),
        details="Timestamps corridos — mismo patron del bug de predicciones (10/06/2026)",
    )


async def check_carry_collecting_funding() -> Check:
    """
    Si el carry tiene una posición abierta, ¿está cobrando funding?

    El funding settlea cada 8h (00/08/16 UTC). Con una posición abierta hace
    más de 10h que no sumó ningún settlement, algo no anda: el loop dejó de
    cobrar, o el par perdió funding en la DB. Sin posición abierta, no aplica
    (el carry puede estar legítimamente afuera si ningún par paga).

    No alerta por "está afuera" — eso es una decisión válida de la estrategia,
    no una falla. Solo alerta si HAY plata trabajando y NO está rindiendo.
    """
    pos = await db.fetch_one(
        "SELECT symbol, entry_time, funding_settlements FROM carry_positions "
        "WHERE exit_time IS NULL AND is_paper = true ORDER BY entry_time DESC LIMIT 1"
    )
    if pos is None:
        return Check(key="carry_idle", ok=True,
                     message="carry: sin posición abierta (no aplica)")

    held_hours = (datetime.now(UTC) - pos["entry_time"]).total_seconds() / 3600
    # Damos margen: la primera posición tarda hasta ~8h en ver su primer
    # settlement. Solo alertamos pasadas 10h con 0 cobros.
    if held_hours >= 10 and pos["funding_settlements"] == 0:
        return Check(
            key="carry_not_collecting", ok=False,
            message=(f"carry: posición {pos['symbol']} abierta hace "
                     f"{held_hours:.0f}h sin cobrar NINGÚN funding"),
            details="¿el loop dejó de cobrar settlements? Revisar carry.loop / funding_rates",
        )
    return Check(
        key="carry_collecting", ok=True,
        message=(f"carry: {pos['symbol']} abierta {held_hours:.0f}h, "
                 f"{pos['funding_settlements']} settlements cobrados ✓"),
    )


async def check_trend_deciding() -> Check:
    """
    ¿El bot de trend sigue tomando su decisión diaria?

    Esta es la lección del collector zombie aplicada al trend: el proceso puede
    estar `active` para systemd, con el collector metiendo velas y Telegram
    callado, mientras el loop que decide murió. Por fuera se ve sano; por
    dentro no está haciendo lo único que tiene que hacer.

    El loop decide una vez por día. El umbral es SLO_TREND_DECISION_H (26h, ver
    docs/slos.md): el peor intervalo real medido sobre 47 decisiones fue de
    24h 16s, así que 26h deja margen para un reinicio sin tolerar un día
    perdido. Antes eran 36h, que dejaban al bot perderse un día entero antes de
    avisar — y un día de demora se come un cuarto del resultado anual.

    OJO con lo que NO se chequea: que haya comprado. Estar en efectivo porque la
    señal está apagada es la estrategia funcionando bien, no una falla — alertar
    por eso sería ruido garantizado.
    """
    row = await db.fetch_one(
        "SELECT MAX(timestamp) AS last FROM trend_signals WHERE is_paper = true")
    last = row["last"] if row else None

    if last is None:
        return Check(key="trend_no_decisions", ok=False,
                     message="trend: no hay NINGUNA decisión registrada",
                     details="¿arrancó el loop? Revisar trend.loop y trend_signals")

    horas = (datetime.now(UTC) - last).total_seconds() / 3600
    if horas >= SLO_TREND_DECISION_H:
        return Check(
            key="trend_stale_decision", ok=False,
            message=f"trend: última decisión hace {horas:.0f}h (debería ser diaria)",
            details="el proceso puede estar vivo con el loop muerto — revisar logs",
        )
    return Check(key="trend_deciding", ok=True,
                 message=f"trend: última decisión hace {horas:.0f}h ✓")


async def check_llm_deciding() -> Check:
    """
    ¿El trader DeepSeek sigue decidiendo? Misma lección que check_trend_deciding,
    con un caso más: el experimento puede no haber arrancado todavía.

    - Sin clave y sin arrancar: OK. Esperar la clave es el estado esperado, no una
      falla; alertar por eso cada hora sería ruido garantizado.
    - Con clave y sin arrancar: alerta si el último intento falló (clave rechazada,
      sin saldo): eso necesita que alguien haga algo.
    - Arrancado: cada cartera de DeepSeek tiene que tener una decisión buena en
      las últimas SLO_TREND_DECISION_H horas (el mismo SLO-1 de 26h). Si se quedó
      sin saldo o llegó al tope del mes, también avisa: el experimento está quieto.
    """
    from src.llm_trader import core
    from src.llm_trader.cerebro import leer_clave

    filas = await db.fetch_all(
        "SELECT variante, MAX(timestamp) FILTER (WHERE estado = 'ok') AS ok, "
        "MIN(timestamp) AS primera, "
        "(ARRAY_AGG(estado ORDER BY timestamp DESC))[1] AS ultimo "
        "FROM llm_decisiones WHERE variante = ANY(%s) GROUP BY variante",
        (list(core.VARIANTES_LLM),))
    por_variante = {f["variante"]: f for f in filas or []}
    arranco = any(f["ok"] for f in por_variante.values())

    if not arranco:
        if leer_clave() is None:
            return Check(key="llm_esperando_clave", ok=True,
                         message="llm: esperando la clave de DeepSeek (no aplica)")
        ultimos = {f["ultimo"] for f in por_variante.values()} - {None}
        malos = ultimos & {"clave_invalida", "sin_saldo"}
        if malos:
            return Check(key="llm_no_arranca", ok=False,
                         message=f"llm: no arranca — {', '.join(sorted(malos))}",
                         details="revisar DEEPSEEK_API_KEY y el saldo de la cuenta")
        return Check(key="llm_arrancando", ok=True,
                     message="llm: clave cargada, arranca desde las 16:30 de Nueva York")

    problemas = []
    for v in core.VARIANTES_LLM:
        f = por_variante.get(v)
        if f is None:
            # Una cartera que se sumó con el experimento en marcha (la 5, el
            # 11/11/2026) no tiene filas hasta su primera vuelta de las 16:30.
            # Alertar antes sería avisar que no decidió algo que todavía no le
            # tocaba. Si esa vuelta falla, queda una fila y la regla de abajo
            # la agarra.
            continue
        if f["ultimo"] == "quebrada":
            # La 6 sin capital (EXP-06): no decide más, a propósito. Ya avisó el
            # Telegram de la liquidación; alertar cada 12 h para siempre enseñaría
            # a ignorar el healthcheck.
            continue
        # Sin ninguna decisión buena, el reloj corre desde su primer intento.
        desde = f["ok"] or f["primera"]
        horas = ((datetime.now(UTC) - desde).total_seconds() / 3600
                 if desde else None)
        if horas is None or horas >= SLO_TREND_DECISION_H:
            motivo = f["ultimo"] if f else "sin decisiones"
            problemas.append(f"{v} sin decidir hace "
                             f"{'?' if horas is None else f'{horas:.0f}h'} ({motivo})")
    if problemas:
        return Check(key="llm_stale_decision", ok=False,
                     message="llm: " + "; ".join(problemas),
                     details="si dice sin_saldo o tope_mensual, hay que cargar la cuenta")
    return Check(key="llm_deciding", ok=True,
                 message="llm: las carteras de DeepSeek decidieron hoy ✓")


async def _muestras_slo(sql: str, params: tuple):
    """
    Consulta `slo_samples` tolerando que la tabla no exista todavía.

    Un VPS al que no se le aplicó la migración (o una base recién creada) no
    puede empezar a mandar alertas por eso: sería alertar sobre el instrumento
    en vez de sobre el bot. Devuelve None y el chequeo se saltea.
    """
    try:
        return await db.fetch_one(sql, params)
    except Exception as e:
        log.debug("slo_samples no disponible: %s", e)
        return None


async def check_slo_memoria() -> Check:
    """
    SLO-3: ¿el proceso se está acercando a que el OOM killer lo mate?

    Mira el PROMEDIO de las últimas horas, no el último valor: lo que mata es el
    consumo sostenido. Un pico aislado lo absorbe el swap y alertar por eso
    sería ruido.

    El incidente que lo justifica: 30 muertes del proceso en 54 días durante el
    carry, varias por OOM killer, con la máquina en 861 de 961 MB. Nadie se
    enteraba hasta mirar el journal.
    """
    row = await _muestras_slo(
        "SELECT COUNT(*) AS n, AVG(valor) AS promedio, MAX(valor) AS pico "
        "FROM slo_samples WHERE metrica = %s "
        "AND timestamp > NOW() - (%s * INTERVAL '1 hour')",
        (metricas.MEMORIA_RSS_MB, SLO_MEMORIA_VENTANA_H),
    )
    if row is None:
        return Check(key="slo_memoria_sin_tabla", ok=True,
                     message="(SLO-3 memoria: sin instrumentación en esta base, skip)")

    n = int(row["n"] or 0)
    if n < SLO_MEMORIA_MIN_MUESTRAS:
        # Puede ser un bot recién arrancado, o Windows (donde no hay /proc y
        # memoria_rss_mb() devuelve None a propósito). No es una falla.
        return Check(key="slo_memoria_sin_datos", ok=True,
                     message=f"(SLO-3 memoria: solo {n} muestras en "
                             f"{SLO_MEMORIA_VENTANA_H}h, skip)")

    promedio = float(row["promedio"])
    pico = float(row["pico"])
    if promedio > SLO_MEMORIA_MB:
        return Check(
            key="slo_memoria_alta", ok=False,
            message=(f"memoria: {promedio:.0f} MB promedio en las últimas "
                     f"{SLO_MEMORIA_VENTANA_H}h (límite {SLO_MEMORIA_MB:.0f} MB)"),
            details=(f"pico {pico:.0f} MB | el VPS tiene 961 MB + 2 GB de swap. "
                     "Revisar si algo quedó cargando pandas en el bot vivo"),
        )
    return Check(key="slo_memoria_ok", ok=True,
                 message=f"memoria: {promedio:.0f} MB promedio, pico {pico:.0f} MB OK")


async def check_slo_binance() -> Check:
    """
    SLO-4: ¿Binance está respondiendo?

    Tasa de error sobre una ventana de 24h, con un mínimo de llamadas: sin ese
    mínimo, "1 error de 3 llamadas" es un 33% de fallas y una alerta que no dice
    nada.

    Se informa también la latencia promedio aunque no dispare alerta: un 0% de
    errores con 30 segundos de latencia es tan malo como un 50% de fallas, y con
    el número a la vista se ve venir.
    """
    row = await _muestras_slo(
        "SELECT "
        " COALESCE(SUM(CASE WHEN metrica = %s THEN valor END), 0) AS errores, "
        " COALESCE(SUM(CASE WHEN metrica IN (%s, %s) THEN valor END), 0) AS total, "
        " AVG(CASE WHEN metrica = %s THEN valor END) AS latencia "
        "FROM slo_samples WHERE metrica IN (%s, %s, %s) "
        "AND timestamp > NOW() - (%s * INTERVAL '1 hour')",
        (metricas.BINANCE_ERROR,
         metricas.BINANCE_OK, metricas.BINANCE_ERROR,
         metricas.BINANCE_LATENCIA,
         metricas.BINANCE_OK, metricas.BINANCE_ERROR, metricas.BINANCE_LATENCIA,
         SLO_BINANCE_VENTANA_H),
    )
    if row is None:
        return Check(key="slo_binance_sin_tabla", ok=True,
                     message="(SLO-4 Binance: sin instrumentación en esta base, skip)")

    total = float(row["total"] or 0)
    if total < SLO_BINANCE_MIN_LLAMADAS:
        return Check(key="slo_binance_sin_datos", ok=True,
                     message=f"(SLO-4 Binance: solo {total:.0f} llamadas en "
                             f"{SLO_BINANCE_VENTANA_H}h, muy poco para un %, skip)")

    errores = float(row["errores"] or 0)
    pct = errores / total * 100
    latencia = float(row["latencia"]) if row["latencia"] is not None else None
    lat_txt = f", latencia {latencia:.2f}s" if latencia is not None else ""

    if pct > SLO_BINANCE_ERROR_PCT:
        return Check(
            key="slo_binance_fallando", ok=False,
            message=(f"Binance: {pct:.1f}% de llamadas fallidas en "
                     f"{SLO_BINANCE_VENTANA_H}h ({errores:.0f} de {total:.0f})"),
            details=(f"límite {SLO_BINANCE_ERROR_PCT:.0f}%{lat_txt}. Si el bot no lee "
                     "precios, no rebalancea: revisar red del VPS y estado de Binance"),
        )
    return Check(key="slo_binance_ok", ok=True,
                 message=(f"Binance: {pct:.1f}% de fallas en {total:.0f} "
                          f"llamadas{lat_txt} OK"))


async def should_alert(check: Check) -> bool:
    """¿Esta alerta ya se mandó en las últimas ALERT_COOLDOWN horas?"""
    cutoff = datetime.now(UTC) - ALERT_COOLDOWN
    row = await db.fetch_one(
        "SELECT MAX(alerted_at) AS last FROM healthcheck_alerts WHERE alert_key = %s",
        (check.key,),
    )
    last_alerted = row["last"] if row else None
    if last_alerted is None:
        return True
    return last_alerted < cutoff


async def record_alert(check: Check) -> None:
    """Registra que se mandó alerta para esta key, para respetar cooldown."""
    await db.execute(
        "INSERT INTO healthcheck_alerts (alert_key, details) VALUES (%s, %s)",
        (check.key, f"{check.message} | {check.details}"),
    )


async def cleanup_old_alerts() -> None:
    """Borra alertas viejas (> 7 días) para que la tabla no crezca infinito."""
    cutoff = datetime.now(UTC) - timedelta(days=7)
    await db.execute(
        "DELETE FROM healthcheck_alerts WHERE alerted_at < %s",
        (cutoff,),
    )


async def run_healthcheck(cfg: dict, report_only: bool = False) -> int:
    """
    Corre todos los chequeos. Si hay fallas, alerta por Telegram.
    Devuelve el numero de checks fallados (0 = todo OK).
    """
    await db.init_pool(cfg)

    checks: list[Check] = []

    # Freshness de cada tabla critica
    for table, threshold in TABLE_FRESHNESS_THRESHOLDS.items():
        try:
            checks.append(await check_table_freshness(table, threshold))
        except Exception as e:
            log.error("Check %s falló: %s", table, e)
            checks.append(Check(
                key=f"check_failed_{table}",
                ok=False,
                message=f"Error chequeando {table}: {e}",
            ))

    # Correccion del funding (valores, no solo freshness)
    try:
        checks.append(await check_funding_matches_official())
    except Exception as e:
        log.error("Funding spot-check failed: %s", e)

    # Carry cobrando funding (si la estrategia carry está activa).
    if cfg.get("carry", {}).get("enabled", False):
        try:
            checks.append(await check_carry_collecting_funding())
        except Exception as e:
            log.error("Carry check failed: %s", e)

    # Trend tomando su decisión diaria (si la estrategia trend está activa).
    if cfg.get("trend", {}).get("enabled", False):
        try:
            checks.append(await check_trend_deciding())
        except Exception as e:
            log.error("Trend check failed: %s", e)

    # Trader DeepSeek decidiendo (si está activo).
    if cfg.get("llm_trader", {}).get("enabled", False):
        try:
            checks.append(await check_llm_deciding())
        except Exception as e:
            log.error("LLM check failed: %s", e)

    # Los SLOs que se miden contra slo_samples (docs/slos.md). Si la base no
    # tiene la instrumentacion todavia, los chequeos se saltean solos.
    for slo_check in (check_slo_memoria, check_slo_binance):
        try:
            checks.append(await slo_check())
        except Exception as e:
            log.error("SLO check %s falló: %s", slo_check.__name__, e)

    # Proceso vivo
    try:
        checks.append(await check_process_alive())
    except Exception as e:
        log.error("Process check failed: %s", e)

    # Errores en log
    try:
        checks.append(await check_recent_errors())
    except Exception as e:
        log.error("Log check failed: %s", e)

    # Imprimir reporte
    print("=" * 60)
    print(f"HEALTHCHECK — {datetime.now(UTC).isoformat()}")
    print("=" * 60)
    fails = 0
    for c in checks:
        marker = "✓" if c.ok else "✗"
        print(f"  {marker} {c.message}")
        if c.details and not c.ok:
            print(f"      └─ {c.details}")
        if not c.ok:
            fails += 1
    print("=" * 60)
    print(f"Resultado: {len(checks) - fails}/{len(checks)} OK")

    if report_only:
        await db.close_pool()
        return fails

    # Mandar alertas por las fallas, respetando cooldown
    alerts_to_send = []
    for c in checks:
        if c.ok:
            continue
        if await should_alert(c):
            alerts_to_send.append(c)
            await record_alert(c)

    if alerts_to_send:
        await _send_telegram_alerts(cfg, alerts_to_send)

    await cleanup_old_alerts()
    await db.close_pool()
    return fails


async def _send_telegram_alerts(cfg: dict, alerts: list[Check]) -> None:
    """Mandar alertas por Telegram. Una sola notif con todas para no spammear."""
    import os
    tg_cfg = cfg.get("telegram", {})
    if not tg_cfg.get("enabled", False):
        log.info("Telegram disabled, %d alertas no enviadas", len(alerts))
        return

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN") or tg_cfg.get("bot_token", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID") or tg_cfg.get("chat_id", "")
    if not bot_token or not chat_id:
        log.warning("Telegram token/chat_id faltante")
        return

    lines = ["⚠️ <b>Alpha Bot Healthcheck</b>", ""]
    for a in alerts:
        lines.append(f"• {a.message}")
        if a.details:
            lines.append(f"   <i>{a.details}</i>")
    lines.append("")
    lines.append("<i>Cooldown: no se repite esta alerta por 12h.</i>")
    msg = "\n".join(lines)

    # announce=False: este es un script efimero de monitoreo — sin esto, cada
    # alerta venia rodeada de "Alpha Bot INICIADO"/"DETENIDO" espurios que
    # hacian parecer que el bot de trading se habia reiniciado.
    notifier = TelegramNotifier(bot_token, chat_id)
    await notifier.init(announce=False)
    try:
        await notifier.send_message(msg)
        log.info("Telegram alert enviada (%d issues)", len(alerts))
    finally:
        await notifier.close(announce=False)


def main() -> int:
    # En consolas Windows con cp1252, imprimir los marcadores unicode del
    # reporte tiraba UnicodeEncodeError y el healthcheck moria a mitad del
    # output (detectado 10/06/2026). errors="replace" degrada a '?' en vez
    # de crashear; en el VPS (UTF-8) no cambia nada.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(description="Alpha Bot healthcheck")
    parser.add_argument(
        "--report", action="store_true",
        help="Solo imprimir estado, no mandar Telegram ni registrar alertas",
    )
    args = parser.parse_args()

    cfg = load_config()
    setup_logging(level="INFO", log_file=None)  # log a stdout (cron lo redirige)

    fails = asyncio.run(run_healthcheck(cfg, report_only=args.report))
    return 1 if fails > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
