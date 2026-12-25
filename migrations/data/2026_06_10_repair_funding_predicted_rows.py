"""
Repara las filas de funding_rates que el collector vivo guardo con la
PREDICCION del funding en lugar de la tasa LIQUIDADA (bug arreglado el
10/06/2026 en src/collector/funding.py — ver ese commit para el detalle).

Que hace:
  1. Baja de Binance (fetch_funding_rate_history, fuente settled) todas las
     tasas liquidadas desde --since (default 2026-04-10, cubre el fresh start
     del 15/04) para los pares de la whitelist.
  2. Compara contra las filas de la DB (matcheando timestamps redondeados al
     minuto, porque el fundingTime oficial trae jitter de milisegundos).
  3. Hace backup de las filas afectadas en funding_rates_pred_backup_20260610,
     luego UPDATE de las que difieren e INSERT de settlements faltantes.
  4. Borra filas "fantasma" con timestamp posterior al ultimo settlement
     oficial (predicciones de un settlement que todavia no ocurrio, dejadas
     por el collector viejo).

Idempotente: en una segunda corrida no encuentra diferencias y no toca nada.

Uso:
    .venv/Scripts/python.exe migrations/data/2026_06_10_repair_funding_predicted_rows.py --dry-run
    .venv/Scripts/python.exe migrations/data/2026_06_10_repair_funding_predicted_rows.py --target=local
    # En el VPS (o via tunel con --target=vps desde local):
    .venv/bin/python migrations/data/2026_06_10_repair_funding_predicted_rows.py --target=local
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, UTC
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.compat import patch_event_loop  # noqa: E402
patch_event_loop()

import ccxt.async_support as ccxt  # noqa: E402
import psycopg  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

from src import pairs as pair_registry  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")

BACKUP_TABLE = "funding_rates_pred_backup_20260610"


def connect(target: str) -> psycopg.Connection:
    port = 5433 if target == "vps" else int(os.getenv("POSTGRES_PORT", "5432"))
    return psycopg.connect(
        host="localhost",
        port=port,
        dbname=os.getenv("POSTGRES_DB", "alpha_bot"),
        user=os.getenv("POSTGRES_USER", "postgres"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def round_to_minute(dt: datetime) -> datetime:
    epoch_ms = dt.timestamp() * 1000
    rounded = int(round(epoch_ms / 60000.0)) * 60000
    return datetime.fromtimestamp(rounded / 1000, tz=UTC)


async def fetch_official(symbols: list[str], since: datetime) -> dict:
    """{symbol: {ts_redondeado_a_minuto: rate}} con tasas LIQUIDADAS de Binance."""
    exchange = ccxt.binance({"options": {"defaultType": "future"}, "enableRateLimit": True})
    official: dict = {}
    try:
        await exchange.load_markets()
        since_ms = int(since.timestamp() * 1000)
        for symbol in symbols:
            rows: dict = {}
            cursor = since_ms
            while True:
                batch = await exchange.fetch_funding_rate_history(symbol, since=cursor, limit=1000)
                if not batch:
                    break
                for r in batch:
                    if r.get("fundingRate") is None or not r.get("timestamp"):
                        continue
                    ts = round_to_minute(
                        datetime.fromtimestamp(r["timestamp"] / 1000, tz=UTC)
                    )
                    rows[ts] = float(r["fundingRate"])
                last = batch[-1]["timestamp"]
                if last <= cursor:
                    break
                cursor = last + 1
            official[symbol] = rows
            print(f"  {symbol}: {len(rows)} settlements oficiales desde {since.date()}")
    finally:
        await exchange.close()
    return official


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["local", "vps"], default="local")
    parser.add_argument("--since", default="2026-04-10",
                        help="Fecha desde la que reparar (default: 2026-04-10)")
    parser.add_argument("--pairs", choices=["whitelist", "approved"], default="whitelist",
                        help="Que lista de config/pairs.yaml usar (default: whitelist). "
                             "Con 'approved' + --since viejo sirve ademas como backfill "
                             "COMPLETO de funding settled para el universo del sweep "
                             "(inserta todos los settlements faltantes con timestamp "
                             "redondeado al minuto, sin duplicar los existentes).")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    since = datetime.fromisoformat(args.since).replace(tzinfo=UTC)
    symbols = (
        pair_registry.approved() if args.pairs == "approved"
        else pair_registry.whitelist()
    )
    print(f"[{datetime.now(UTC).strftime('%H:%M:%S')}] target={args.target} "
          f"dry_run={args.dry_run} since={since.date()} pares={len(symbols)}")

    print("\n--- Bajando tasas liquidadas oficiales de Binance ---")
    official = asyncio.run(fetch_official(symbols, since))

    conn = connect(args.target)
    updates: list[tuple] = []   # (symbol, ts_db, rate_db, rate_oficial)
    inserts: list[tuple] = []   # (symbol, ts, rate)
    phantoms: list[tuple] = []  # (symbol, ts_db) filas con ts > ultimo settlement oficial

    with conn.cursor() as cur:
        for symbol in symbols:
            off = official.get(symbol) or {}
            if not off:
                print(f"  AVISO: sin datos oficiales para {symbol}, lo salteo.")
                continue
            last_official_ts = max(off)

            cur.execute(
                "SELECT timestamp, rate FROM funding_rates "
                "WHERE symbol = %s AND timestamp >= %s ORDER BY timestamp",
                (symbol, since),
            )
            db_rows = cur.fetchall()
            seen_official_ts = set()
            for ts_db, rate_db in db_rows:
                ts_key = round_to_minute(ts_db.astimezone(UTC))
                if ts_key in off:
                    seen_official_ts.add(ts_key)
                    if abs(float(rate_db) - off[ts_key]) > 1e-12:
                        updates.append((symbol, ts_db, float(rate_db), off[ts_key]))
                elif ts_key > last_official_ts:
                    phantoms.append((symbol, ts_db))
                # ts en rango pero sin settlement oficial en ese minuto: lo dejamos
                # (puede ser una fila historica con jitter ya cubierta por otra key).

            for ts_key, rate in off.items():
                if ts_key not in seen_official_ts:
                    inserts.append((symbol, ts_key, rate))

    print(f"\nFilas con valor distinto al oficial (UPDATE): {len(updates):,}")
    print(f"Settlements oficiales faltantes (INSERT):     {len(inserts):,}")
    print(f"Filas fantasma a futuro (DELETE):             {len(phantoms):,}")
    for s, ts, dbv, offv in updates[:5]:
        print(f"    ej: {s} {ts}  db={dbv:.8f} -> oficial={offv:.8f}")

    if args.dry_run:
        print("\nDRY-RUN: no se modifica nada.")
        conn.close()
        return

    if not updates and not inserts and not phantoms:
        print("\nNada que reparar. Listo.")
        conn.close()
        return

    with conn:
        with conn.cursor() as cur:
            # Backup de filas afectadas antes de tocarlas (regla del directorio).
            cur.execute(
                f"CREATE TABLE IF NOT EXISTS {BACKUP_TABLE} "
                f"(LIKE funding_rates INCLUDING ALL)"
            )
            affected = [(s, ts) for s, ts, _, _ in updates] + phantoms
            for symbol, ts in affected:
                cur.execute(
                    f"INSERT INTO {BACKUP_TABLE} "
                    f"SELECT * FROM funding_rates WHERE symbol = %s AND timestamp = %s "
                    f"ON CONFLICT DO NOTHING",
                    (symbol, ts),
                )

            for symbol, ts, _dbv, offv in updates:
                cur.execute(
                    "UPDATE funding_rates SET rate = %s WHERE symbol = %s AND timestamp = %s",
                    (offv, symbol, ts),
                )
            for symbol, ts, rate in inserts:
                cur.execute(
                    "INSERT INTO funding_rates (symbol, timestamp, rate, mark_price) "
                    "VALUES (%s, %s, %s, NULL) ON CONFLICT (symbol, timestamp) DO UPDATE "
                    "SET rate = EXCLUDED.rate",
                    (symbol, ts, rate),
                )
            for symbol, ts in phantoms:
                cur.execute(
                    "DELETE FROM funding_rates WHERE symbol = %s AND timestamp = %s",
                    (symbol, ts),
                )

    print(f"\nOK: {len(updates):,} updates, {len(inserts):,} inserts, "
          f"{len(phantoms):,} deletes. Backup en {BACKUP_TABLE}.")
    conn.close()


if __name__ == "__main__":
    main()
