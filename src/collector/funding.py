"""Collect funding rate data from Binance Futures."""

import logging
from datetime import datetime, UTC

import ccxt.async_support as ccxt

from src import db

log = logging.getLogger("alpha_bot.collector.funding")


async def backfill_funding(
    pairs: list[str],
    days: int = 90,
    exchange: ccxt.binance | None = None,
):
    """Download historical funding rates for all pairs."""
    close_exchange = False
    if exchange is None:
        exchange = ccxt.binance({"options": {"defaultType": "future"}})
        close_exchange = True

    try:
        await exchange.load_markets()
        since_ms = int(
            (datetime.now(UTC).timestamp() - days * 86400) * 1000
        )

        for symbol in pairs:
            log.info("Backfilling funding for %s (%d days)...", symbol, days)
            all_rates = []
            current_since = since_ms

            while True:
                try:
                    rates = await exchange.fetch_funding_rate_history(
                        symbol, since=current_since, limit=1000
                    )
                except Exception as e:
                    log.warning("Failed to fetch funding for %s: %s", symbol, e)
                    break

                if not rates:
                    break

                all_rates.extend(rates)
                last_ts = rates[-1]["timestamp"]
                if last_ts <= current_since:
                    break
                current_since = last_ts + 1

            if all_rates:
                params = [
                    (
                        symbol,
                        datetime.fromtimestamp(r["timestamp"] / 1000, tz=UTC),
                        r["fundingRate"],
                        r.get("markPrice"),
                    )
                    for r in all_rates
                ]
                await db.execute_many(
                    """
                    INSERT INTO funding_rates (symbol, timestamp, rate, mark_price)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (symbol, timestamp) DO NOTHING
                    """,
                    params,
                )
                log.info("  Stored %d funding rates for %s", len(params), symbol)
    finally:
        if close_exchange:
            await exchange.close()


async def collect_latest_funding(
    pairs: list[str],
    exchange: ccxt.binance | None = None,
):
    """Fetch the most recent SETTLED funding rates for all pairs.

    Por que history y no fetch_funding_rate (10/06/2026): para Binance, ccxt
    mapea fetch_funding_rate al endpoint premiumIndex, que devuelve la
    PREDICCION en curso del proximo settlement (lastFundingRate, recalculada
    en tiempo real) con timestamp del PROXIMO cierre (nextFundingTime). Con
    ON CONFLICT DO NOTHING, la primera prediccion del ciclo (~8h antes del
    settlement, la de mayor error) quedaba congelada como si fuera la tasa
    real. Verificado contra la API oficial: NINGUN valor guardado por el
    collector vivo coincidia con la tasa liquidada. El bot decidia senales
    con datos distintos a los del backtest (que usa history = settled).

    fetch_funding_rate_history devuelve tasas LIQUIDADAS con su timestamp
    real de settlement — la misma fuente que usa el backfill. limit=3 cubre
    las ultimas ~24h, asi una caida corta del collector no deja huecos.

    ON CONFLICT DO UPDATE (no DO NOTHING): repara en el camino las filas
    que el collector viejo dejo con la prediccion congelada. Para settled
    rates el valor no cambia, asi que el UPDATE es idempotente.

    Redondeo del timestamp al minuto: el fundingTime oficial trae jitter de
    milisegundos (p.ej. 16:00:00.016) y las filas viejas del collector vivo
    estan en :00 exacto — sin redondeo, el ON CONFLICT no matchearia y
    duplicariamos settlements. NOTA: el backfill historico guarda el ts crudo
    (con ms); no se redondea ahi para no duplicar la historia ya cargada.
    """
    close_exchange = False
    if exchange is None:
        exchange = ccxt.binance({"options": {"defaultType": "future"}})
        close_exchange = True

    try:
        for symbol in pairs:
            try:
                rates = await exchange.fetch_funding_rate_history(symbol, limit=3)
                for r in rates or []:
                    if r.get("fundingRate") is None or not r.get("timestamp"):
                        continue
                    ts_ms_rounded = int(round(r["timestamp"] / 60000.0)) * 60000
                    ts = datetime.fromtimestamp(ts_ms_rounded / 1000, tz=UTC)
                    await db.execute(
                        """
                        INSERT INTO funding_rates (symbol, timestamp, rate, mark_price)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (symbol, timestamp) DO UPDATE SET rate = EXCLUDED.rate
                        """,
                        (symbol, ts, r["fundingRate"], r.get("markPrice")),
                    )
            except Exception as e:
                log.warning("Failed to fetch latest funding for %s: %s", symbol, e)
    finally:
        if close_exchange:
            await exchange.close()
