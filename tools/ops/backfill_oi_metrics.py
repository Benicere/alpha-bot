"""
Backfill de OPEN INTEREST historico desde Binance Vision (metrics diarios).

Para que sirve: EXP-02 (señal compuesta funding+OI) necesita OI historico de
anios, y la tabla open_interest solo tiene snapshots de 5-min del collector
vivo (desde abril 2026). Binance Vision publica metrics DIARIOS por par desde
~dic-2021 con granularidad 5-min:
  data/futures/um/daily/metrics/{PAR}/{PAR}-metrics-YYYY-MM-DD.zip

Este tool descarga esos archivos, resamplea a 1 punto POR HORA (la fila de
minuto :00 — el funding es cada 8h, OI horario sobra para confirmacion) y los
guarda en una tabla SEPARADA `open_interest_hist`:
  - NO se mezcla con `open_interest` (otra fuente, otra granularidad; mezclar
    snapshots vivos con historico resampleado contaminaria ambos usos).
  - PRIMARY KEY (symbol, timestamp) + ON CONFLICT DO NOTHING = idempotente.
  - Resume: si un (par, dia) ya tiene filas, se saltea sin pedir el zip.

Uso:
  .venv/Scripts/python.exe -m tools.ops.backfill_oi_metrics                  # 36 approved
  .venv/Scripts/python.exe -m tools.ops.backfill_oi_metrics --from-config whitelist
  .venv/Scripts/python.exe -m tools.ops.backfill_oi_metrics --since 2021-12-01

404 esperados: pares listados despues de la fecha pedida no tienen archivo ese
dia — se cuenta y se sigue, no es error.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import sys
import time
import zipfile
from datetime import date, datetime, timedelta, UTC

import aiohttp

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from src.config import load_config
from src import db
from src import pairs as pair_registry
from tools.ops.backfill_extended import _ccxt_to_binance

BASE_URL = "https://data.binance.vision/data/futures/um/daily/metrics"
METRICS_START = date(2021, 12, 1)  # Vision no tiene metrics antes de esto
CONCURRENCY = 8

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS open_interest_hist (
    symbol      TEXT NOT NULL,
    timestamp   TIMESTAMPTZ NOT NULL,
    oi_value    DOUBLE PRECISION NOT NULL,
    oi_notional DOUBLE PRECISION,
    PRIMARY KEY (symbol, timestamp)
)
"""


def _parse_day_zip(payload: bytes) -> list[tuple[str, float, float | None]]:
    """Extrae del zip diario las filas de minuto :00 (1 por hora).

    Devuelve [(create_time_str, sum_open_interest, sum_open_interest_value)].
    """
    out = []
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        name = zf.namelist()[0]
        with zf.open(name) as f:
            reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))
            for row in reader:
                ts = row["create_time"]
                # create_time viene "YYYY-MM-DD HH:MM:SS" — quedarse con :00
                if not ts[14:16] == "00":
                    continue
                try:
                    oi = float(row["sum_open_interest"])
                except (ValueError, KeyError):
                    continue
                try:
                    notional = float(row["sum_open_interest_value"])
                except (ValueError, KeyError):
                    notional = None
                out.append((ts, oi, notional))
    return out


async def _fetch_day(session: aiohttp.ClientSession, sem: asyncio.Semaphore,
                     pair_bin: str, day: date) -> tuple[date, bytes | None]:
    url = f"{BASE_URL}/{pair_bin}/{pair_bin}-metrics-{day.isoformat()}.zip"
    async with sem:
        for attempt in range(3):
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as resp:
                    if resp.status == 404:
                        return day, None
                    resp.raise_for_status()
                    return day, await resp.read()
            except Exception:
                if attempt == 2:
                    return day, None
                await asyncio.sleep(2 ** attempt)
    return day, None


async def _existing_days(symbol_ccxt: str) -> set[date]:
    rows = await db.fetch_all(
        "SELECT DISTINCT DATE(timestamp AT TIME ZONE 'UTC') AS d "
        "FROM open_interest_hist WHERE symbol = %s",
        (symbol_ccxt,),
    )
    return {r["d"] for r in rows}


async def backfill_pair(session: aiohttp.ClientSession, symbol_ccxt: str,
                        since: date, until: date) -> tuple[int, int]:
    """Devuelve (filas insertadas, dias 404)."""
    pair_bin = _ccxt_to_binance(symbol_ccxt)
    have = await _existing_days(symbol_ccxt)
    days = []
    d = since
    while d <= until:
        if d not in have:
            days.append(d)
        d += timedelta(days=1)
    if not days:
        return 0, 0

    sem = asyncio.Semaphore(CONCURRENCY)
    inserted = 0
    missing = 0
    # Por tandas para no acumular zips en memoria
    for i in range(0, len(days), 64):
        chunk = days[i:i + 64]
        results = await asyncio.gather(
            *(_fetch_day(session, sem, pair_bin, day) for day in chunk)
        )
        rows = []
        for day, payload in results:
            if payload is None:
                missing += 1
                continue
            for ts_str, oi, notional in _parse_day_zip(payload):
                ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S").replace(
                    tzinfo=UTC
                )
                rows.append((symbol_ccxt, ts, oi, notional))
        if rows:
            async with db.get_conn() as conn:
                async with conn.cursor() as cur:
                    await cur.executemany(
                        "INSERT INTO open_interest_hist "
                        "(symbol, timestamp, oi_value, oi_notional) "
                        "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                        rows,
                    )
            inserted += len(rows)
    return inserted, missing


async def main():
    parser = argparse.ArgumentParser(description="Backfill OI historico (Vision metrics)")
    parser.add_argument("--from-config", choices=["whitelist", "approved"],
                        default="approved",
                        help="Universo a descargar desde config/pairs.yaml (default: approved)")
    parser.add_argument("--since", type=str, default=METRICS_START.isoformat(),
                        metavar="YYYY-MM-DD")
    args = parser.parse_args()

    since = max(date.fromisoformat(args.since), METRICS_START)
    until = date.today() - timedelta(days=1)  # el dia de hoy aun no esta publicado

    cfg = load_config()
    await db.init_pool(cfg)
    symbols = (pair_registry.whitelist() if args.from_config == "whitelist"
               else pair_registry.approved())

    async with db.get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(CREATE_TABLE_SQL)

    print(f"OI backfill: {len(symbols)} pares | {since} -> {until}", flush=True)
    t0 = time.time()
    total_ins = 0
    try:
        async with aiohttp.ClientSession() as session:
            for n, sym in enumerate(symbols, 1):
                t1 = time.time()
                ins, miss = await backfill_pair(session, sym, since, until)
                total_ins += ins
                print(f"  [{n}/{len(symbols)}] {sym}: +{ins:,} filas "
                      f"({miss} dias sin archivo) en {time.time() - t1:.0f}s",
                      flush=True)
    finally:
        await db.close_pool()
    print(f"Listo: {total_ins:,} filas en {(time.time() - t0) / 60:.1f} min", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
