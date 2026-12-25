"""Collect OHLCV candle data from Binance Futures."""

import logging
from datetime import datetime, UTC

import ccxt.async_support as ccxt

from src import db

log = logging.getLogger("alpha_bot.collector.candles")


async def backfill_candles(
    pairs: list[str],
    timeframe: str = "1h",
    days: int = 90,
    exchange: ccxt.binance | None = None,
):
    """Download historical candles for all pairs."""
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
            log.info("Backfilling %s candles for %s (%d days)...", timeframe, symbol, days)
            all_candles = []
            current_since = since_ms

            while True:
                try:
                    ohlcv = await exchange.fetch_ohlcv(
                        symbol, timeframe, since=current_since, limit=1500
                    )
                except Exception as e:
                    log.warning("Failed to fetch candles for %s: %s", symbol, e)
                    break

                if not ohlcv:
                    break

                all_candles.extend(ohlcv)
                last_ts = ohlcv[-1][0]
                if last_ts <= current_since:
                    break
                current_since = last_ts + 1

            if all_candles:
                params = [
                    (
                        symbol,
                        datetime.fromtimestamp(c[0] / 1000, tz=UTC),
                        timeframe,
                        c[1],  # open
                        c[2],  # high
                        c[3],  # low
                        c[4],  # close
                        c[5],  # volume
                    )
                    for c in all_candles
                ]
                await db.execute_many(
                    """
                    INSERT INTO candles (symbol, timestamp, timeframe, open, high, low, close, volume)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (symbol, timeframe, timestamp) DO NOTHING
                    """,
                    params,
                )
                log.info("  Stored %d candles for %s", len(params), symbol)
    finally:
        if close_exchange:
            await exchange.close()


async def collect_latest_candles(
    pairs: list[str],
    timeframe: str = "1h",
    exchange: ccxt.binance | None = None,
):
    """Fetch the most recent candles for all pairs."""
    close_exchange = False
    if exchange is None:
        exchange = ccxt.binance({"options": {"defaultType": "future"}})
        close_exchange = True

    try:
        await exchange.load_markets()
        for symbol in pairs:
            try:
                ohlcv = await exchange.fetch_ohlcv(symbol, timeframe, limit=2)
                if ohlcv:
                    # Store the most recent complete candle (second to last)
                    c = ohlcv[-2] if len(ohlcv) > 1 else ohlcv[-1]
                    await db.execute(
                        """
                        INSERT INTO candles (symbol, timestamp, timeframe, open, high, low, close, volume)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (symbol, timeframe, timestamp) DO NOTHING
                        """,
                        (
                            symbol,
                            datetime.fromtimestamp(c[0] / 1000, tz=UTC),
                            timeframe,
                            c[1], c[2], c[3], c[4], c[5],
                        ),
                    )
            except Exception as e:
                log.warning("Failed to fetch candle for %s: %s", symbol, e)
    finally:
        if close_exchange:
            await exchange.close()
