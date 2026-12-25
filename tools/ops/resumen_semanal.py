"""
Latido semanal por Telegram: qué hizo el bot esta semana y si sigue sano.

POR QUÉ EXISTE (leer antes de borrarlo por "manda mensajes aburridos"):

El bot de trend puede pasar semanas sin operar — es su comportamiento normal
cuando el mercado no está en tendencia. Con las alertas del healthcheck sueltas,
el silencio es AMBIGUO: no se puede distinguir "todo bien, no hubo nada que
hacer" de "el healthcheck también se murió y por eso no avisa".

Este mensaje invierte esa lógica: si el domingo NO llega, algo está roto aunque
no se sepa qué. Es un *dead man's switch*. El valor no está en el contenido del
mensaje —que va a ser aburrido casi siempre— sino en su ausencia.

Es el agujero que dejó el collector zombie: 42 días con todo aparentemente
normal, justamente porque lo que tenía que avisar estaba roto.

Corre por cron los domingos. NO toca el bot: solo lee la DB.

Uso:
  .venv/bin/python -m tools.ops.resumen_semanal            # arma y manda
  .venv/bin/python -m tools.ops.resumen_semanal --report   # solo imprime
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import logging
import os
import sys
from datetime import datetime, timedelta, UTC

from src import db
from src.config import load_config
from src.utils.telegram import TelegramNotifier

log = logging.getLogger("alpha_bot.resumen_semanal")

VENTANA = timedelta(days=7)
# Si el último dato de mercado es más viejo que esto, el bot está decidiendo a
# ciegas o directamente no está decidiendo.
FRESCURA_MAX = timedelta(hours=6)


async def juntar_datos(is_paper: bool = True) -> dict:
    """Todo lo que el mensaje necesita, en una sola pasada por la DB."""
    desde = datetime.now(UTC) - VENTANA

    ultimo = await db.fetch_one(
        "SELECT equity, cash, invested_usd, signals, drawdown_pct, timestamp "
        "FROM trend_snapshots WHERE is_paper = %s ORDER BY timestamp DESC LIMIT 1",
        (is_paper,))
    hace_semana = await db.fetch_one(
        "SELECT equity FROM trend_snapshots WHERE is_paper = %s AND timestamp <= %s "
        "ORDER BY timestamp DESC LIMIT 1", (is_paper, desde))
    decisiones = await db.fetch_one(
        "SELECT COUNT(*) AS n, MAX(timestamp) AS ultima FROM trend_signals "
        "WHERE is_paper = %s AND timestamp >= %s", (is_paper, desde))
    ordenes = await db.fetch_all(
        "SELECT timestamp, symbol, side, usd_amount, price FROM trend_trades "
        "WHERE is_paper = %s AND timestamp >= %s ORDER BY timestamp", (is_paper, desde))
    vela = await db.fetch_one("SELECT MAX(timestamp) AS t FROM candles")
    inicial = load_config()["paper_trading"]["initial_balance"]

    return {"ultimo": ultimo, "hace_semana": hace_semana, "decisiones": decisiones,
            "ordenes": ordenes or [], "ultima_vela": vela["t"] if vela else None,
            "inicial": float(inicial)}


def armar_mensaje(d: dict) -> str:
    ahora = datetime.now(UTC)
    L = ["📊 <b>Alpha Bot — resumen semanal</b>",
         f"<i>{ahora:%d/%m/%Y}</i>", ""]

    u = d["ultimo"]
    if not u:
        L.append("⚠️ <b>No hay ningún snapshot en la base.</b>")
        L.append("El bot no registró nada: revisar que esté corriendo.")
        return "\n".join(L)

    equity, inicial = float(u["equity"]), d["inicial"]
    total_pct = (equity / inicial - 1) * 100
    L.append(f"💰 Capital: <b>${equity:,.2f}</b> ({total_pct:+.2f}% desde el inicio)")

    if d["hace_semana"]:
        prev = float(d["hace_semana"]["equity"])
        sem = (equity / prev - 1) * 100 if prev else 0.0
        L.append(f"📈 Esta semana: <b>{sem:+.2f}%</b>")

    # Dónde está la plata
    invertido = float(u["invested_usd"] or 0)
    if invertido > 1:
        activos = (u["signals"] or "?").replace("/USDT:USDT", "")
        L.append(f"🟢 Estado: <b>COMPRADO</b> en {activos} "
                 f"(${invertido:,.2f} invertidos)")
    else:
        L.append("🔵 Estado: <b>EN EFECTIVO</b> (ningún activo sobre su media de 200d)")

    dd = float(u["drawdown_pct"] or 0)
    if dd > 1:
        L.append(f"📉 Caída desde el pico: {dd:.1f}%")

    # Actividad
    n_dec = int(d["decisiones"]["n"]) if d["decisiones"] else 0
    L.append("")
    L.append(f"🔄 Decisiones esta semana: <b>{n_dec}</b> · "
             f"Órdenes: <b>{len(d['ordenes'])}</b>")
    for o in d["ordenes"]:
        icono = "🟢" if o["side"] == "BUY" else "🔴"
        sym = o["symbol"].replace("/USDT:USDT", "")
        L.append(f"   {icono} {o['timestamp']:%d/%m} {o['side']} {sym} "
                 f"${float(o['usd_amount']):,.2f} @ ${float(o['price']):,.2f}")
    if not d["ordenes"]:
        L.append("   <i>Sin operaciones — normal si la señal está apagada.</i>")

    # Salud: lo que hace que este mensaje sirva de algo
    L.append("")
    problemas = []
    if n_dec < 5:
        problemas.append(f"solo {n_dec} decisiones en 7 días (deberían ser ~7)")
    if d["ultima_vela"] is None:
        problemas.append("no hay velas en la base")
    elif datetime.now(UTC) - d["ultima_vela"] > FRESCURA_MAX:
        atraso = (datetime.now(UTC) - d["ultima_vela"]).total_seconds() / 3600
        problemas.append(f"los datos de mercado están {atraso:.0f}h atrasados")

    if problemas:
        L.append("⚠️ <b>Revisar:</b>")
        for p in problemas:
            L.append(f"   • {p}")
    else:
        L.append("✅ Salud: decide todos los días, datos frescos.")

    L.append("")
    L.append("<i>Si un domingo no llega este mensaje, algo se rompió.</i>")
    return "\n".join(L)


# ── Trader DeepSeek (desde 02/11/2026) ──────────────────────────────────────
# Misma idea del latido, para la estrategia que corre hoy. El trend de arriba
# queda para cuando se lo reactive: sus tablas viven archivadas como *_87d.

async def juntar_datos_llm() -> dict:
    from src.llm_trader import ciclo

    desde = datetime.now(UTC) - VENTANA
    ahora_snap = await db.fetch_all(
        "SELECT DISTINCT ON (variante) variante, equity, tenencias FROM llm_snapshots "
        "ORDER BY variante, timestamp DESC")
    antes_snap = await db.fetch_all(
        "SELECT DISTINCT ON (variante) variante, equity FROM llm_snapshots "
        "WHERE timestamp <= %s ORDER BY variante, timestamp DESC", (desde,))
    decisiones = await db.fetch_all(
        "SELECT variante, COUNT(*) FILTER (WHERE estado = 'ok') AS ok, "
        # Una liquidación de la 6 se anota como fila pero no es una decisión fallida.
        "COUNT(*) FILTER (WHERE estado NOT IN ('ok', 'liquidacion')) AS fallidas "
        "FROM llm_decisiones "
        "WHERE timestamp >= %s GROUP BY variante", (desde,))
    inicio = await ciclo.inicio_del_experimento()
    inicios = await db.fetch_all(
        "SELECT variante, MIN(timestamp) AS t FROM llm_decisiones WHERE estado = 'ok' "
        "GROUP BY variante")
    gasto = await db.fetch_one(
        "SELECT COALESCE(SUM(costo_usd), 0) AS g FROM llm_decisiones WHERE timestamp >= %s",
        (desde,))
    aciertos = await db.fetch_all(
        "SELECT variante, COUNT(*) AS n, AVG(POWER(prob_sube - CASE WHEN subio THEN 1 "
        "ELSE 0 END, 2)) AS brier FROM llm_predicciones WHERE resuelta_at IS NOT NULL "
        "GROUP BY variante")
    vela = await db.fetch_one("SELECT MAX(timestamp) AS t FROM candles")
    return {
        "ahora": {s["variante"]: s for s in ahora_snap or []},
        "antes": {s["variante"]: float(s["equity"]) for s in antes_snap or []},
        "decisiones": {d["variante"]: d for d in decisiones or []},
        "inicio": inicio,
        "inicio_por_cartera": {f["variante"]: f["t"] for f in inicios or []},
        "gasto_semana": float(gasto["g"]) if gasto else 0.0,
        "aciertos": {a["variante"]: a for a in aciertos or []},
        "ultima_vela": vela["t"] if vela else None,
        "inicial": float(load_config()["paper_trading"]["initial_balance"]),
    }


def armar_mensaje_llm(d: dict) -> str:
    from src.llm_trader import core

    ahora = datetime.now(UTC)
    L = ["📊 <b>Alpha Bot — resumen semanal (trader DeepSeek)</b>",
         f"<i>{ahora:%d/%m/%Y}</i>", ""]
    if d["inicio"] is None:
        L.append("⏳ <b>El experimento todavía no arrancó</b>: falta la clave de DeepSeek "
                 "o su saldo. Las cuatro carteras arrancan juntas el día que conteste.")
    else:
        dias = (ahora - d["inicio"]).days + 1
        L.append(f"Día {dias} del experimento.")
        L.append("")
        for v in core.VARIANTES:
            s = d["ahora"].get(v)
            if not s:
                continue
            eq = float(s["equity"])
            linea = (f"<b>{core.NOMBRES[v]}</b>: ${eq:,.2f} "
                     f"({(eq / d['inicial'] - 1) * 100:+.2f}%)")
            if v in d["antes"] and d["antes"][v]:
                linea += f" · semana {(eq / d['antes'][v] - 1) * 100:+.2f}%"
            L.append(linea)
            a = d["aciertos"].get(v)
            if a and a["n"]:
                L.append(f"   predicciones: {a['n']} resueltas, Brier {float(a['brier']):.3f} "
                         "(0,250 = tirar una moneda)")
        L.append("")
        L.append(f"💸 Gasto en DeepSeek esta semana: ${d['gasto_semana']:.2f}")

    problemas = []
    if d["inicio"] is not None:
        for v in core.VARIANTES_LLM:
            n_ok = int((d["decisiones"].get(v) or {}).get("ok") or 0)
            # Una cartera que arrancó en medio de la semana (la 5, el 11/11/2026)
            # no puede tener siete decisiones: se le pide una por día desde que
            # arrancó, con el mismo margen de dos que a las demás. Una que no
            # arrancó ni lo intentó todavía no se cuenta.
            t_v = d.get("inicio_por_cartera", {}).get(v)
            if t_v is None and v not in d["decisiones"]:
                continue
            dias_v = 7 if t_v is None else min(7, (ahora - t_v).days + 1)
            if n_ok < max(0, dias_v - 2):
                problemas.append(f"{core.NOMBRES[v]}: solo {n_ok} decisiones en "
                                 f"{dias_v} días")
    if d["ultima_vela"] is None:
        problemas.append("no hay velas en la base")
    elif ahora - d["ultima_vela"] > FRESCURA_MAX:
        atraso = (ahora - d["ultima_vela"]).total_seconds() / 3600
        problemas.append(f"los datos de mercado están {atraso:.0f}h atrasados")

    L.append("")
    if problemas:
        L.append("⚠️ <b>Revisar:</b>")
        L += [f"   • {p}" for p in problemas]
    else:
        L.append("✅ Salud: decide todos los días, datos frescos.")
    L.append("")
    L.append("<i>Si un domingo no llega este mensaje, algo se rompió.</i>")
    return "\n".join(L)


async def run(solo_reporte: bool) -> int:
    cfg = load_config()
    await db.init_pool(cfg)
    try:
        if cfg.get("llm_trader", {}).get("enabled", False):
            msg = armar_mensaje_llm(await juntar_datos_llm())
        else:
            datos = await juntar_datos(cfg["paper_trading"]["enabled"])
            msg = armar_mensaje(datos)
    finally:
        await db.close_pool()

    print(msg.replace("<b>", "").replace("</b>", "")
             .replace("<i>", "").replace("</i>", ""))
    if solo_reporte:
        return 0

    tg = cfg.get("telegram", {})
    if not tg.get("enabled"):
        log.warning("Telegram deshabilitado en config: no se manda nada")
        return 0
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or tg.get("bot_token", "")
    chat = os.environ.get("TELEGRAM_CHAT_ID") or tg.get("chat_id", "")
    if not token or not chat:
        log.warning("Falta token o chat_id de Telegram")
        return 1

    # announce=False: sin esto, el resumen viene rodeado de "Alpha Bot
    # INICIADO/DETENIDO" y parece que el bot de trading se reinicio (mismo
    # motivo que en healthcheck.py).
    notifier = TelegramNotifier(token, chat)
    await notifier.init(announce=False)
    try:
        await notifier.send_message(msg)
        log.info("Resumen semanal enviado")
    finally:
        await notifier.close(announce=False)
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="Resumen semanal por Telegram")
    ap.add_argument("--report", action="store_true",
                    help="solo imprime, no manda el mensaje")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    return asyncio.run(run(args.report))


if __name__ == "__main__":
    sys.exit(main())
