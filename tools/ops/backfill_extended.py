"""
Extended Historical Backfill from Binance Data Vision.

Downloads funding rates and 1h candles from Binance's public data archive.
Data goes back to 2020 for major pairs.

Usage:
    .venv/Scripts/python.exe run_backfill_extended.py                    # Default: 2 years, top 20 pairs
    .venv/Scripts/python.exe run_backfill_extended.py --months 36        # 3 years
    .venv/Scripts/python.exe run_backfill_extended.py --pairs 10         # Top 10 only (faster)
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import csv
import io
import logging
import zipfile
from datetime import datetime, UTC

import aiohttp

from src.config import load_config
from src.utils.logging import setup_logging
from src import db

log = logging.getLogger("alpha_bot.backfill_extended")

BASE_URL = "https://data.binance.vision/data/futures/um/monthly"

# Los pares se leen de config/pairs.yaml (Mandamiento 1) via --from-config.
# Hasta el 10/06/2026 habia una lista hardcodeada de 30 pares que ya no
# coincidia con el universo real (incluia MATIC/FTM/RUNE/SUSHI, faltaban
# los aprobados nuevos) — el tipico duplicado que se pudre en silencio.


def _ccxt_to_binance(sym: str) -> str:
    """'BTC/USDT:USDT' -> 'BTCUSDT' (tambien maneja '1000PEPE/USDT:USDT')."""
    return sym.split("/")[0] + "USDT"

# Map Binance symbol -> ccxt-style symbol for our DB
def to_ccxt_symbol(binance_sym: str) -> str:
    """BTCUSDT -> BTC/USDT:USDT"""
    base = binance_sym.replace("USDT", "")
    # Handle edge cases like 1000SHIBUSDT
    if binance_sym.endswith("USDT"):
        base = binance_sym[:-4]
    return f"{base}/USDT:USDT"


def generate_months(n_months: int) -> list[str]:
    """Generate YYYY-MM strings going back n_months from now."""
    now = datetime.now(UTC)
    months = []
    for i in range(n_months):
        year = now.year
        month = now.month - i
        while month <= 0:
            month += 12
            year -= 1
        months.append(f"{year}-{month:02d}")
    return list(reversed(months))


async def download_zip(session: aiohttp.ClientSession, url: str) -> bytes | None:
    """Download a ZIP file, return bytes or None if not found."""
    try:
        async with session.get(url) as resp:
            if resp.status == 200:
                return await resp.read()
            elif resp.status == 404:
                return None
            else:
                log.warning("HTTP %d for %s", resp.status, url)
                return None
    except Exception as e:
        log.error("Download error %s: %s", url, e)
        return None


async def backfill_funding_rates(
    session: aiohttp.ClientSession,
    pairs: list[str],
    months: list[str],
):
    """Download and insert funding rates from Binance Data Vision."""
    total_inserted = 0

    for pair in pairs:
        symbol = to_ccxt_symbol(pair)
        pair_count = 0

        for month in months:
            url = f"{BASE_URL}/fundingRate/{pair}/{pair}-fundingRate-{month}.zip"
            data = await download_zip(session, url)
            if data is None:
                continue

            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    csv_name = z.namelist()[0]
                    with z.open(csv_name) as f:
                        content = f.read().decode("utf-8")

                reader = csv.DictReader(io.StringIO(content))
                rows = []
                for row in reader:
                    ts_ms = int(row["calc_time"])
                    rate = float(row["last_funding_rate"])
                    ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
                    rows.append((symbol, ts, rate, None))

                if rows:
                    await db.execute_many(
                        """
                        INSERT INTO funding_rates (symbol, timestamp, rate, mark_price)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (symbol, timestamp) DO NOTHING
                        """,
                        rows,
                    )
                    pair_count += len(rows)

            except Exception as e:
                log.error("Error processing %s %s: %s", pair, month, e)

        if pair_count > 0:
            log.info("  %s: %d funding rates", symbol, pair_count)
            total_inserted += pair_count

    return total_inserted


async def backfill_candles(
    session: aiohttp.ClientSession,
    pairs: list[str],
    months: list[str],
):
    """Download and insert 1h candles from Binance Data Vision."""
    total_inserted = 0

    for pair in pairs:
        symbol = to_ccxt_symbol(pair)
        pair_count = 0

        for month in months:
            url = f"{BASE_URL}/klines/{pair}/1h/{pair}-1h-{month}.zip"
            data = await download_zip(session, url)
            if data is None:
                continue

            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    csv_name = z.namelist()[0]
                    with z.open(csv_name) as f:
                        content = f.read().decode("utf-8")

                lines = content.strip().split("\n")
                # Check if first line is header
                first = lines[0]
                if first.startswith("open_time"):
                    lines = lines[1:]

                rows = []
                for line in lines:
                    parts = line.split(",")
                    if len(parts) < 6:
                        continue
                    ts_ms = int(parts[0])
                    ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
                    o, h, l, c, v = float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4]), float(parts[5])
                    rows.append((symbol, ts, "1h", o, h, l, c, v))

                if rows:
                    await db.execute_many(
                        """
                        INSERT INTO candles (symbol, timestamp, timeframe, open, high, low, close, volume)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (symbol, timeframe, timestamp) DO NOTHING
                        """,
                        rows,
                    )
                    pair_count += len(rows)

            except Exception as e:
                log.error("Error processing candles %s %s: %s", pair, month, e)

        if pair_count > 0:
            log.info("  %s: %d candles", symbol, pair_count)
            total_inserted += pair_count

    return total_inserted


async def main():
    parser = argparse.ArgumentParser(description="Extended historical backfill")
    parser.add_argument("--months", type=int, default=24, help="Months of history (default: 24)")
    parser.add_argument(
        "--from-config", choices=["whitelist", "approved"], default="approved",
        help="Lista de config/pairs.yaml a backfillear (default: approved — el universo del sweep)",
    )
    parser.add_argument(
        "--candles-only", action="store_true",
        help="Solo velas. Para el funding usar el script de reparacion "
             "(migrations/data/2026_06_10_repair_funding_predicted_rows.py), que "
             "inserta tasas SETTLED con timestamp redondeado al minuto. Este "
             "backfill de funding usa los timestamps crudos del archivo (con "
             "jitter de ms) y mezclado con filas redondeadas DUPLICA settlements.",
    )
    parser.add_argument("--funding-only", action="store_true", help="Solo funding rates.")
    args = parser.parse_args()

    from src import pairs as pair_registry

    cfg = load_config()
    setup_logging("INFO")
    await db.init_pool(cfg)

    ccxt_pairs = (
        pair_registry.approved() if args.from_config == "approved"
        else pair_registry.whitelist()
    )
    pairs = [_ccxt_to_binance(p) for p in ccxt_pairs]
    months = generate_months(args.months)

    print(f"Extended Backfill: {len(pairs)} pairs x {len(months)} months")
    print(f"Period: {months[0]} to {months[-1]}")
    print(f"Pairs: {', '.join(pairs)}")
    print()

    try:
        async with aiohttp.ClientSession() as session:
            if not args.candles_only:
                print("=== Downloading Funding Rates ===")
                fr_count = await backfill_funding_rates(session, pairs, months)
                print(f"Total funding rates inserted: {fr_count:,}")
                print()

            if not args.funding_only:
                print("=== Downloading 1h Candles ===")
                kl_count = await backfill_candles(session, pairs, months)
                print(f"Total candles inserted: {kl_count:,}")

        # Summary
        print()
        print("=" * 50)
        fr_total = await db.fetch_one("SELECT COUNT(*) as cnt FROM funding_rates")
        kl_total = await db.fetch_one("SELECT COUNT(*) as cnt FROM candles")
        symbols = await db.fetch_one("SELECT COUNT(DISTINCT symbol) as cnt FROM funding_rates")
        date_range = await db.fetch_one(
            "SELECT MIN(timestamp) as min_ts, MAX(timestamp) as max_ts FROM funding_rates"
        )
        print("DB totals:")
        print(f"  Funding rates: {fr_total['cnt']:,}")
        print(f"  Candles:       {kl_total['cnt']:,}")
        print(f"  Symbols:       {symbols['cnt']}")
        print(f"  Date range:    {date_range['min_ts']} to {date_range['max_ts']}")
        print("=" * 50)

    finally:
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
