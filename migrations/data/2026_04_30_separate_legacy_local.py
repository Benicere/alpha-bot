"""
Separa datos pre-fresh-start (15/04/2026) en tablas *_legacy en la DB LOCAL.

Contexto:
La DB local tenía datos arrastrados de antes del fresh start del 15/04/2026 (cuando se
borró todo en el VPS). Esos datos representan la historia de un bot anterior que operaba
con pares manipulados (ARIA, BULLA, SIREN, 4) y son MUY valiosos como evidencia del por qué
hoy operamos con criterio.

Decisión de arquitectura: NO se borran. Se mueven a tablas *_legacy para tener separación
clara entre "lo de ahora" (espejo del VPS) y "lo de antes" (lección aprendida).

Criterio de corte:
- trades, signals, portfolio_snapshots, signal_rankings, liquidations, open_interest:
  todo lo previo al 15/04/2026 va a legacy.
- funding_rates, candles: todo lo de pares NO aprobados va a legacy (sin importar fecha).
- trades adicionalmente: cualquier símbolo NO aprobado va a legacy (incluso si la fecha es
  posterior al cutoff; capturamos los SIREN/BULLA/4 del 14-15/04).

Solo se aplica a la DB LOCAL. La DB del VPS no necesita esta separación porque
el fresh start del 15/04 borró los datos viejos directamente.

Uso:
    .venv/Scripts/python.exe migrations/data/2026_04_30_separate_legacy_local.py
    .venv/Scripts/python.exe migrations/data/2026_04_30_separate_legacy_local.py --dry-run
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

from src import pairs as pair_registry  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")

CUTOFF_TS = "2026-04-15 00:00:00+00:00"

TIME_TABLES = [
    ("trades", "entry_time"),
    ("signals", "timestamp"),
    ("portfolio_snapshots", "timestamp"),
    ("signal_rankings", "timestamp"),
    ("liquidations", "timestamp"),
    ("open_interest", "timestamp"),
]
SYMBOL_TABLES = ["funding_rates", "candles"]


def connect_local() -> psycopg.Connection:
    return psycopg.connect(
        host="localhost",
        port=5432,
        dbname=os.getenv("POSTGRES_DB", "alpha_bot"),
        user=os.getenv("POSTGRES_USER", "postgres"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def split_by_time(cur, tbl: str, ts_col: str, dry_run: bool) -> tuple[int, int]:
    cur.execute(f"SELECT COUNT(*) FROM {tbl} WHERE {ts_col} < %s", (CUTOFF_TS,))
    n_legacy = cur.fetchone()[0]
    if n_legacy == 0:
        return 0, 0
    if dry_run:
        return n_legacy, 0
    cur.execute(f"CREATE TABLE IF NOT EXISTS {tbl}_legacy (LIKE {tbl} INCLUDING ALL)")
    cur.execute(
        f"INSERT INTO {tbl}_legacy SELECT * FROM {tbl} WHERE {ts_col} < %s "
        "ON CONFLICT DO NOTHING",
        (CUTOFF_TS,),
    )
    moved = cur.rowcount
    cur.execute(f"DELETE FROM {tbl} WHERE {ts_col} < %s", (CUTOFF_TS,))
    deleted = cur.rowcount
    return moved, deleted


def split_by_symbol(cur, tbl: str, approved: list[str], dry_run: bool) -> tuple[int, int]:
    cur.execute(f"SELECT COUNT(*) FROM {tbl} WHERE symbol != ALL(%s)", (approved,))
    n_legacy = cur.fetchone()[0]
    if n_legacy == 0:
        return 0, 0
    if dry_run:
        return n_legacy, 0
    cur.execute(f"CREATE TABLE IF NOT EXISTS {tbl}_legacy (LIKE {tbl} INCLUDING ALL)")
    cur.execute(
        f"INSERT INTO {tbl}_legacy SELECT * FROM {tbl} WHERE symbol != ALL(%s) "
        "ON CONFLICT DO NOTHING",
        (approved,),
    )
    moved = cur.rowcount
    cur.execute(f"DELETE FROM {tbl} WHERE symbol != ALL(%s)", (approved,))
    deleted = cur.rowcount
    return moved, deleted


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    approved = pair_registry.approved()
    print(f"[{datetime.now().strftime('%H:%M:%S')}] dry_run={args.dry_run}")
    print(f"Cutoff temporal: {CUTOFF_TS}")
    print(f"Pares aprobados: {len(approved)}\n")

    with connect_local() as conn:
        with conn.cursor() as cur:
            print("--- Separación por timestamp (pre-15/04 → legacy) ---")
            for tbl, ts_col in TIME_TABLES:
                moved, deleted = split_by_time(cur, tbl, ts_col, args.dry_run)
                print(f"  {tbl:<25} legacy={moved:>8,}  borrado_de_live={deleted:>8,}")

            print("\n--- Separación por símbolo (no aprobados → legacy) ---")
            for tbl in SYMBOL_TABLES:
                moved, deleted = split_by_symbol(cur, tbl, approved, args.dry_run)
                print(f"  {tbl:<25} legacy={moved:>8,}  borrado_de_live={deleted:>8,}")

            # Trades de SIREN/BULLA/4 que cayeron post-cutoff (15/04 madrugada UTC):
            # también van a legacy porque su símbolo no está en approved.
            print("\n--- Trades con símbolo no aprobado (pase final) ---")
            moved, deleted = split_by_symbol(cur, "trades", approved, args.dry_run)
            print(f"  trades                    legacy={moved:>8,}  borrado_de_live={deleted:>8,}")

        if not args.dry_run:
            conn.commit()
            print("\nCommit OK.")
        else:
            print("\nDRY-RUN: rollback.")

    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Listo.")


if __name__ == "__main__":
    main()
