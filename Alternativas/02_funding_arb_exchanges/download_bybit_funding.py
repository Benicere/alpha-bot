"""
ALT-02 — Descarga del funding histórico de Bybit (settled) vía ccxt.

Guarda un CSV por par en Alternativas/02_funding_arb_exchanges/data/
(datos de experimento: se mantienen encapsulados acá, NO van a la DB de
producción — la DB es del bot, esta carpeta es del laboratorio).

Uso:
  .venv/Scripts/python.exe Alternativas/02_funding_arb_exchanges/download_bybit_funding.py
"""

from __future__ import annotations

import asyncio
import csv
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import ccxt.async_support as ccxt

# Pares líquidos presentes en Binance Y Bybit con historia larga.
PAIRS = [
    "BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT", "XRP/USDT:USDT",
    "DOGE/USDT:USDT", "BNB/USDT:USDT", "ADA/USDT:USDT", "LTC/USDT:USDT",
    "LINK/USDT:USDT", "AVAX/USDT:USDT",
]
SINCE_MS = 1640995200000  # 2022-01-01 — ventana del criterio pre-registrado
OUT_DIR = Path(__file__).parent / "data"


async def fetch_pair(ex, symbol: str) -> list[dict]:
    rows = []
    since = SINCE_MS
    while True:
        batch = await ex.fetch_funding_rate_history(symbol, since=since, limit=200)
        if not batch:
            break
        rows.extend(batch)
        new_since = batch[-1]["timestamp"] + 1
        if new_since <= since:
            break
        since = new_since
        if len(batch) < 200:
            break
    return rows


async def main():
    OUT_DIR.mkdir(exist_ok=True)
    ex = ccxt.bybit({"enableRateLimit": True})
    try:
        for sym in PAIRS:
            rows = await fetch_pair(ex, sym)
            fname = OUT_DIR / f"bybit_funding_{sym.split('/')[0]}.csv"
            with open(fname, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["timestamp_ms", "rate"])
                for r in rows:
                    w.writerow([r["timestamp"], r["fundingRate"]])
            print(f"{sym}: {len(rows):,} settlements -> {fname.name}", flush=True)
    finally:
        await ex.close()


if __name__ == "__main__":
    asyncio.run(main())
