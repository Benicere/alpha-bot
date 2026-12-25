"""
Signal loop: genera senales de funding rate cada 1 hora y las cachea.

Por que este modulo separado:
La generacion de senales y la apertura/cierre de trades son responsabilidades
distintas con cadencias distintas (1h vs 2min). Tenerlas mezcladas en main.py
hacia que un cambio en la logica de filas (ej. agregar otra senal) requiriera
tocar 600 lineas de scope mezclado. Aca el archivo es chico y solo se preocupa
por: traer datos, calcular, ordenar, cachear.

El cache es una lista compartida (`cached_signals`) que el exit_loop consume.
"""

import asyncio
import logging
from datetime import datetime, UTC

from src import db, pairs as pair_registry
from src.signals.funding_rate import compute_funding_signals

log = logging.getLogger("alpha_bot.loops.signal")

# Refresh cada hora — los funding rates de Binance se actualizan cada 8h, mas
# rapido que eso seria gasto inutil; mas lento perderia oportunidades.
SIGNAL_REFRESH_INTERVAL = 3600


def _signal_priority(sig) -> float:
    """
    Prioridad de una senal para ordenar la cola: strength_pct (0..1).

    Usa el campo `strength_pct` guardado en metadata por live.py. Si no esta
    (compatibilidad con senales viejas o test mockeados), cae al strength
    absoluto normalizado por 25 (max teorico con P_short=75).
    """
    md = getattr(sig, "metadata", None) or {}
    if "strength_pct" in md:
        return float(md["strength_pct"])
    return float(sig.strength) / 25.0


async def run_signal_loop(
    cfg, signal_cfg, executor, risk_mgr, portfolio,
    scorer, ml_enabled, cached_signals, notifier, stop_event,
    sensors=None,
):
    """Loop infinito de generacion de senales hasta que stop_event se setee."""
    while not stop_event.is_set():
        try:
            await signal_cycle(
                cfg, signal_cfg, executor, risk_mgr, portfolio,
                scorer, ml_enabled, cached_signals, notifier,
                sensors=sensors,
            )
        except Exception as e:
            log.error("Signal cycle error: %s", e, exc_info=True)
            if notifier:
                try:
                    await notifier.notify_error(str(e))
                except Exception:
                    # Si Telegram falla, no queremos que se caiga el loop por eso.
                    pass

        # Espera hasta el proximo ciclo, pero respeta el stop_event si lo setean
        # antes (apagado interrumpido).
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=SIGNAL_REFRESH_INTERVAL)
        except TimeoutError:
            pass


async def signal_cycle(
    cfg, signal_cfg, executor, risk_mgr, portfolio,
    scorer, ml_enabled, cached_signals, notifier,
    sensors=None,
    dry_check: bool = False,
):
    """Un ciclo de generacion. NO abre trades — eso lo hace el exit_loop."""
    now = datetime.now(UTC)
    log.info("--- Signal cycle at %s ---", now.strftime("%Y-%m-%d %H:%M UTC"))

    signals = []
    all_rankings = []

    if signal_cfg["funding_rate"]["enabled"]:
        funding_signals, rankings = await compute_funding_signals(
            lookback_readings=signal_cfg["funding_rate"]["lookback_readings"],
            percentile_long=signal_cfg["funding_rate"]["percentile_long"],
            percentile_short=signal_cfg["funding_rate"]["percentile_short"],
        )
        signals.extend(funding_signals)
        all_rankings.extend(rankings)

    # Filtro por whitelist (config/pairs.yaml es la fuente unica)
    whitelist = pair_registry.whitelist()
    if whitelist:
        all_rankings = [r for r in all_rankings if r["symbol"] in whitelist]
        signals = [s for s in signals if s.symbol in whitelist]

    # Filtro long-only: descarta señales SHORT antes de cachear. El lado SHORT
    # de esta estrategia no aporta edge estable (sweep 04/06/2026): sacarlo subio
    # el PF de ~1.33 a ~1.75 y bajo el drawdown a la mitad. El ranking conserva
    # todos los pares (para que Grafana muestre el contexto completo); solo se
    # filtran las SEÑALES que el bot podria operar.
    if signal_cfg["funding_rate"].get("long_only", False):
        signals = [s for s in signals if s.direction.value == "LONG"]

    # Persistir rankings (incluso sin senales — para Grafana ver TODOS los pares)
    if all_rankings and not dry_check:
        await save_rankings(all_rankings, executor)

    if not signals:
        log.info("No signals generated this cycle")
        cached_signals.clear()
        return

    log.info("Generated %d raw signals", len(signals))

    if dry_check:
        log.info("DRY CHECK — signals generated but not traded:")
        for sig in sorted(signals, key=_signal_priority, reverse=True):
            log.info(
                "  %s %s %s strength=%.2f (%.0f%% del maximo)",
                sig.signal_type, sig.direction.value, sig.symbol,
                sig.strength, _signal_priority(sig) * 100,
            )
        return

    # Persistir senales
    for sig in signals:
        await sig.store(db)

    # Filtro ML opcional (Fase 3, hoy deshabilitado)
    if ml_enabled and scorer.is_ready:
        signals = await _apply_ml_filter(signals, scorer)

    # Ordenar por strength_pct descendente y cachear. strength_pct es el % del
    # maximo posible de cada lado, asi LONG y SHORT compiten en la misma escala
    # (la strength absoluta tiene escalas asimetricas: con P15/P75, LONG va de
    # 0..15 y SHORT va de 0..25). Cambiado 28/05/2026 por aplicar a senales del
    # sweep estricto donde la asimetria es operativa.
    signals.sort(key=_signal_priority, reverse=True)
    cached_signals.clear()
    cached_signals.extend(signals)

    log.info(
        "Cached %d signals (sorted by strength_pct): %s",
        len(cached_signals),
        ", ".join(
            f"{s.symbol}({s.strength:.2f}/{_signal_priority(s) * 100:.0f}%)"
            for s in cached_signals[:5]
        ),
    )

    # Observacion de pares freezeados (notificar si se descongelan o si llevan
    # mucho tiempo freezeados)
    if not dry_check and notifier:
        await _observe_frozen_pairs(risk_mgr, executor, notifier)

    # Sensores de contexto de mercado (NO actuadores, solo alertas informativas).
    if not dry_check and sensors:
        await _evaluate_sensors(sensors, all_rankings)


async def _apply_ml_filter(signals, scorer):
    """Carga features de DB y filtra senales que no superen el threshold del modelo."""
    import pandas as pd

    funding_rows = await db.fetch_all(
        "SELECT symbol, timestamp, rate FROM funding_rates ORDER BY symbol, timestamp"
    )
    funding_df = pd.DataFrame(funding_rows)
    if not funding_df.empty:
        funding_df["timestamp"] = pd.to_datetime(funding_df["timestamp"], utc=True)

    candle_rows = await db.fetch_all(
        "SELECT symbol, timestamp, open, high, low, close, volume "
        "FROM candles WHERE timeframe = '1h' ORDER BY symbol, timestamp"
    )
    candles_df = pd.DataFrame(candle_rows)
    if not candles_df.empty:
        candles_df["timestamp"] = pd.to_datetime(candles_df["timestamp"], utc=True)

    oi_rows = await db.fetch_all(
        "SELECT symbol, timestamp, oi_notional FROM open_interest ORDER BY symbol, timestamp"
    )
    oi_df = pd.DataFrame(oi_rows)
    if not oi_df.empty:
        oi_df["timestamp"] = pd.to_datetime(oi_df["timestamp"], utc=True)

    signal_dicts = [
        {
            "symbol": s.symbol,
            "timestamp": s.timestamp,
            "direction": s.direction.value,
            "strength": s.strength,
            "cumulative_funding": s.metadata.get("cumulative_funding", 0),
        }
        for s in signals
    ]
    scored = scorer.filter_signals(signal_dicts, funding_df, candles_df, oi_df)
    log.info("ML filter: %d/%d signals passed", len(scored), len(signals))
    passed_symbols = {s["signal"]["symbol"] for s in scored}
    return [s for s in signals if s.symbol in passed_symbols]


async def _evaluate_sensors(sensors: dict, rankings: list[dict]) -> None:
    """
    Ejecuta los sensores de contexto: macro skew, BTC regime, calendar macro.

    Cada sensor maneja su propio cooldown y estado en memoria. Una falla
    individual no debe romper el ciclo de senales.
    """
    macro = sensors.get("macro")
    if macro:
        try:
            await macro.evaluate(rankings)
        except Exception as e:
            log.error("Macro detector failed: %s", e)

    btc = sensors.get("btc_regime")
    if btc:
        try:
            await btc.evaluate()
        except Exception as e:
            log.error("BTC regime watcher failed: %s", e)

    cal = sensors.get("macro_calendar")
    if cal:
        try:
            await cal.evaluate()
        except Exception as e:
            log.error("Macro calendar failed: %s", e)


async def _observe_frozen_pairs(risk_mgr, executor, notifier):
    """Chequea si algun par freezeado se puede descongelar y notifica."""
    try:
        events = await risk_mgr.observe_frozen_pairs(executor)
        for ev in events:
            if ev["type"] == "unfrozen":
                await notifier.notify_pair_unfrozen(
                    ev["symbol"], ev["price"], ev["funding_pct"]
                )
            elif ev["type"] == "alert":
                await notifier.notify_pair_still_frozen(
                    ev["symbol"], ev["hours_frozen"], ev["price"],
                    ev["price_at_freeze"], ev["funding_pct"], ev["volume_ok"],
                )
    except Exception as e:
        log.error("Frozen pair observation error: %s", e)


async def save_rankings(rankings: list[dict], executor):
    """
    Persiste el snapshot del ranking de senales en signal_rankings.

    Esta tabla es la que alimenta el panel de Grafana "competencia por slots":
    incluye TODOS los pares de la whitelist, con o sin senal activa, para que
    se pueda ver visualmente cual quedo cerca del threshold.
    """
    open_trades = await executor.get_open_trades()
    open_symbols = {t["symbol"] for t in open_trades} if open_trades else set()

    params = [
        (
            r["timestamp"], r["symbol"], r["cumulative_funding"],
            r["global_percentile"], r["direction"], r["strength"],
            r.get("strength_pct", 0.0),
            r["has_signal"], r["symbol"] in open_symbols,
        )
        for r in rankings
    ]

    await db.execute_many(
        """
        INSERT INTO signal_rankings
            (timestamp, symbol, cumulative_funding, global_percentile,
             direction, strength, strength_pct, has_signal, has_position)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        params,
    )

    log.debug("Saved %d signal rankings to DB", len(rankings))

    # Actualizar live_prices para TODA la whitelist (no solo trades abiertos),
    # para que Grafana muestre precios sin esperar al exit_loop (que solo toca
    # pares con posicion abierta). Agregado 29/05/2026; hasta el 10/06/2026 este
    # refresh estaba DUPLICADO (un bloque serial + esta version paralela), o sea
    # 16 requests a Binance por ciclo en vez de 8. Quedo solo la paralela.
    if executor:
        await _refresh_live_prices(rankings, executor)


async def _refresh_live_prices(rankings: list[dict], executor) -> None:
    """Refresca live_prices para todos los rankings en paralelo."""
    async def fetch_and_store(symbol: str):
        try:
            price = await executor.get_current_price(symbol)
            if price:
                await db.execute(
                    """INSERT INTO live_prices (symbol, price, updated_at)
                       VALUES (%s, %s, NOW())
                       ON CONFLICT (symbol) DO UPDATE
                       SET price = EXCLUDED.price, updated_at = NOW()""",
                    (symbol, price),
                )
        except Exception:
            # Una falla aca no debe romper el ciclo — los precios se reintentan
            # en el proximo ciclo igual.
            pass

    await asyncio.gather(*(fetch_and_store(r["symbol"]) for r in rankings))
