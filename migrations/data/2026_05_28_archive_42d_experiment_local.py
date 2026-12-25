"""
Archiva el experimento de paper trading de 42 días (15/04/2026 - 28/05/2026) en LOCAL.

Contexto:
El experimento corrió en el VPS con config vieja (P15/P97, sweep con look-ahead bias).
Resultado al 28/05: PF=0.86, equity $935.88, drawdown 14.58%, 0 SHORTs en 42 días.
El autor decidió resetear y arrancar con la config del sweep estricto (P15/P75 PF=1.48).

Antes del reset, los datos del experimento se preservan en LOCAL como `*_42d`
para análisis futuro. NO se usa `*_legacy` porque ese sufijo ya está ocupado por
el experimento pre-15/04 (separado por `2026_04_30_separate_legacy_local.py`).

Tablas que se archivan (movidas a `*_42d`, vaciadas del live):
  - trades (entry_time >= 2026-04-15)
  - signals (timestamp >= 2026-04-15)
  - signal_rankings (timestamp >= 2026-04-15)
  - portfolio_snapshots (timestamp >= 2026-04-15)
  - frozen_pairs (todos los rows actuales)
  - circuit_breaker_state (todos los rows actuales)

Tablas que NO se tocan (datos de mercado o infra, se mantienen vivas):
  funding_rates, candles, open_interest, liquidations, monitored_pairs,
  benchmarks, sweep_results, healthcheck_alerts, live_prices, alembic_version.

Idempotente: si se corre dos veces, la segunda no duplica datos (ON CONFLICT DO NOTHING
+ DELETE que ya no encuentra rows).

Solo se aplica a la DB LOCAL. La DB del VPS se resetea con otro script aparte
(`2026_05_28_reset_vps_for_p15p75.py`) que TRUNCATE en vez de archivar.

Uso:
    .venv/Scripts/python.exe migrations/data/2026_05_28_archive_42d_experiment_local.py --dry-run
    .venv/Scripts/python.exe migrations/data/2026_05_28_archive_42d_experiment_local.py
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

import psycopg
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

CUTOFF_TS = "2026-04-15 00:00:00+00:00"
ARCHIVE_SUFFIX = "_42d"

TIME_TABLES = [
    ("trades", "entry_time"),
    ("signals", "timestamp"),
    ("signal_rankings", "timestamp"),
    ("portfolio_snapshots", "timestamp"),
]

FULL_TABLES = [
    "frozen_pairs",
    "circuit_breaker_state",
]


def connect_local() -> psycopg.Connection:
    return psycopg.connect(
        host="localhost",
        port=5432,
        dbname=os.getenv("POSTGRES_DB", "alpha_bot"),
        user=os.getenv("POSTGRES_USER", "postgres"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def archive_by_time(cur, tbl: str, ts_col: str, dry_run: bool) -> tuple[int, int]:
    archive_tbl = f"{tbl}{ARCHIVE_SUFFIX}"
    cur.execute(f"SELECT COUNT(*) FROM {tbl} WHERE {ts_col} >= %s", (CUTOFF_TS,))
    n_to_archive = cur.fetchone()[0]
    if n_to_archive == 0:
        return 0, 0
    if dry_run:
        return n_to_archive, 0
    cur.execute(f"CREATE TABLE IF NOT EXISTS {archive_tbl} (LIKE {tbl} INCLUDING ALL)")
    cur.execute(
        f"INSERT INTO {archive_tbl} SELECT * FROM {tbl} WHERE {ts_col} >= %s "
        "ON CONFLICT DO NOTHING",
        (CUTOFF_TS,),
    )
    moved = cur.rowcount
    cur.execute(f"DELETE FROM {tbl} WHERE {ts_col} >= %s", (CUTOFF_TS,))
    deleted = cur.rowcount
    return moved, deleted


def archive_full(cur, tbl: str, dry_run: bool) -> tuple[int, int]:
    archive_tbl = f"{tbl}{ARCHIVE_SUFFIX}"
    cur.execute(f"SELECT COUNT(*) FROM {tbl}")
    n_to_archive = cur.fetchone()[0]
    if n_to_archive == 0:
        return 0, 0
    if dry_run:
        return n_to_archive, 0
    cur.execute(f"CREATE TABLE IF NOT EXISTS {archive_tbl} (LIKE {tbl} INCLUDING ALL)")
    cur.execute(
        f"INSERT INTO {archive_tbl} SELECT * FROM {tbl} "
        "ON CONFLICT DO NOTHING"
    )
    moved = cur.rowcount
    cur.execute(f"DELETE FROM {tbl}")
    deleted = cur.rowcount
    return moved, deleted


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    print(f"[{datetime.now().strftime('%H:%M:%S')}] dry_run={args.dry_run}")
    print(f"Cutoff temporal: {CUTOFF_TS}")
    print(f"Sufijo archivo: {ARCHIVE_SUFFIX}\n")

    with connect_local() as conn:
        with conn.cursor() as cur:
            print("--- Archivo por timestamp (>= 2026-04-15 -> _42d) ---")
            for tbl, ts_col in TIME_TABLES:
                moved, deleted = archive_by_time(cur, tbl, ts_col, args.dry_run)
                print(f"  {tbl:<25} archivado={moved:>8,}  borrado_de_live={deleted:>8,}")

            print("\n--- Archivo completo (rows actuales -> _42d) ---")
            for tbl in FULL_TABLES:
                moved, deleted = archive_full(cur, tbl, args.dry_run)
                print(f"  {tbl:<25} archivado={moved:>8,}  borrado_de_live={deleted:>8,}")

        if not args.dry_run:
            conn.commit()
            print("\nCommit OK.")
        else:
            print("\nDRY-RUN: rollback.")

    with connect_local() as conn:
        with conn.cursor() as cur:
            print("\n--- Verificacion post-ejecucion ---")
            for tbl, _ in TIME_TABLES:
                cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                live = cur.fetchone()[0]
                archive_tbl = f"{tbl}{ARCHIVE_SUFFIX}"
                try:
                    cur.execute(f"SELECT COUNT(*) FROM {archive_tbl}")
                    arch = cur.fetchone()[0]
                except psycopg.errors.UndefinedTable:
                    arch = "(no existe)"
                    conn.rollback()
                print(f"  {tbl:<25} live={live:>8}  archivado={arch}")
            for tbl in FULL_TABLES:
                cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                live = cur.fetchone()[0]
                archive_tbl = f"{tbl}{ARCHIVE_SUFFIX}"
                try:
                    cur.execute(f"SELECT COUNT(*) FROM {archive_tbl}")
                    arch = cur.fetchone()[0]
                except psycopg.errors.UndefinedTable:
                    arch = "(no existe)"
                    conn.rollback()
                print(f"  {tbl:<25} live={live:>8}  archivado={arch}")

    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Listo.")


if __name__ == "__main__":
    main()
