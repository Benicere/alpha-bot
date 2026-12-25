"""Collect open interest data from Binance Futures."""

import logging
from datetime import datetime, UTC

import aiohttp

from src import db

log = logging.getLogger("alpha_bot.collector.open_interest")

# Binance Futures API endpoint for OI (ccxt doesn't expose this well)
OI_URL = "https://fapi.binance.com/fapi/v1/openInterest"
OI_HIST_URL = "https://futures.binance.com/futures/data/openInterestHist"


def _pair_to_binance_symbol(pair: str) -> str:
    """Convert 'BTC/USDT:USDT' to 'BTCUSDT'."""
    return pair.split("/")[0] + "USDT"


async def collect_current_oi(pairs: list[str]):
    """Fetch current open interest for all pairs."""
    now = datetime.now(UTC)

    async with aiohttp.ClientSession() as session:
        for pair in pairs:
            binance_sym = _pair_to_binance_symbol(pair)
            try:
                async with session.get(
                    OI_URL, params={"symbol": binance_sym}
                ) as resp:
                    if resp.status != 200:
                        continue
                    data = await resp.json()

                oi_value = float(data["openInterest"])

                # Get current price for notional calculation
                async with session.get(
                    "https://fapi.binance.com/fapi/v1/ticker/price",
                    params={"symbol": binance_sym},
                ) as resp2:
                    price_data = await resp2.json()
                    price = float(price_data["price"])

                oi_notional = oi_value * price

                await db.execute(
                    """
                    INSERT INTO open_interest (symbol, timestamp, oi_value, oi_notional, price)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (pair, now, oi_value, oi_notional, price),
                )
            except Exception as e:
                log.warning("Failed to fetch OI for %s: %s", pair, e)


async def backfill_oi(pairs: list[str], days: int = 30):
    """Fetch historical OI (5min intervals, max 30 days from Binance)."""
    async with aiohttp.ClientSession() as session:
        for pair in pairs:
            binance_sym = _pair_to_binance_symbol(pair)
            log.info("Backfilling OI for %s (%d days)...", pair, days)

            try:
                start_ms = int(
                    (datetime.now(UTC).timestamp() - days * 86400) * 1000
                )
                all_data = []

                while True:
                    # Todo va como str: aiohttp acepta un mapping de valores
                    # simples, y un dict con int y str mezclados se infiere como
                    # dict[str, object], que no encaja en su firma. Binance
                    # recibe query params, o sea texto, en cualquier caso.
                    params = {
                        "symbol": binance_sym,
                        "period": "5m",
                        "startTime": str(start_ms),
                        "limit": "500",
                    }
                    async with session.get(OI_HIST_URL, params=params) as resp:
                        if resp.status != 200:
                            break
                        data = await resp.json()

                    if not data:
                        break

                    all_data.extend(data)
                    start_ms = int(data[-1]["timestamp"]) + 1

                if all_data:
                    db_params = [
                        (
                            pair,
                            datetime.fromtimestamp(
                                int(d["timestamp"]) / 1000, tz=UTC
                            ),
                            float(d["sumOpenInterest"]),
                            float(d["sumOpenInterestValue"]),
                            (
                                float(d["sumOpenInterestValue"])
                                / float(d["sumOpenInterest"])
                                if float(d["sumOpenInterest"]) > 0
                                else None
                            ),
                        )
                        for d in all_data
                    ]
                    await db.execute_many(
                        """
                        INSERT INTO open_interest (symbol, timestamp, oi_value, oi_notional, price)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        db_params,
                    )
                    log.info("  Stored %d OI snapshots for %s", len(db_params), pair)
            except Exception as e:
                log.warning("Failed to backfill OI for %s: %s", pair, e)
