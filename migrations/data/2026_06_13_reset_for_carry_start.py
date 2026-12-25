"""
Reset del estado de trading para el ARRANQUE DEL CARRY delta-neutral (13/06/2026).

Contexto: la tesis predictiva de funding murió con método (campaña 10-12/06 +
serie Alternativas). El carry delta-neutral (EXP-03) es la única estrategia que
pasó criterio + stress, y se implementó como módulo operable (src/carry/). Este
script deja la DB limpia para que el carry arranque de cero con $1000 en paper,
tanto en LOCAL como en el VPS.

Que TRUNCA (estado de AMBAS estrategias, arranca de cero):
  - Funding mean reversion (muerta, se deja de operar):
      trades, signals, signal_rankings, portfolio_snapshots, frozen_pairs,
      circuit_breaker_state, benchmarks, live_prices
  - Carry (la nueva, por si hubo corridas de prueba):
      carry_positions, carry_snapshots
  - healthcheck_alerts (cooldowns viejos).

Que NO toca (datos de mercado — el carry los necesita FRESCOS):
  funding_rates (la materia prima del carry), candles, open_interest,
  open_interest_hist, liquidations, monitored_pairs, sweep_results,
  alembic_version.

IMPORTANTE: correr la migración de schema ANTES (alembic upgrade head) para que
carry_positions / carry_snapshots existan. Si no existen, este script las
saltea con aviso (idempotente).

Uso (LOCAL):
    .venv/Scripts/python.exe migrations/data/2026_06_13_reset_for_carry_start.py --dry-run
    .venv/Scripts/python.exe migrations/data/2026_06_13_reset_for_carry_start.py
Uso (VPS, dentro del VPS):
    .venv/bin/python migrations/data/2026_06_13_reset_for_carry_start.py --dry-run
    .venv/bin/python migrations/data/2026_06_13_reset_for_carry_start.py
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

TABLES_TO_RESET = [
    # estrategia de funding (muerta)
    "trades", "signals", "signal_rankings", "portfolio_snapshots",
    "frozen_pairs", "circuit_breaker_state", "benchmarks", "live_prices",
    # carry (nueva)
    "carry_positions", "carry_snapshots",
    # cooldowns de alertas
    "healthcheck_alerts",
]


def connect() -> psycopg.Connection:
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "alpha_bot"),
        user=os.getenv("POSTGRES_USER", "postgres"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def _table_exists(cur, tbl: str) -> bool:
    cur.execute("SELECT to_regclass(%s)", (f"public.{tbl}",))
    return cur.fetchone()[0] is not None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    print(f"[{datetime.now().strftime('%H:%M:%S')}] reset_for_carry_start dry_run={args.dry_run}\n")

    with connect() as conn:
        with conn.cursor() as cur:
            present = [t for t in TABLES_TO_RESET if _table_exists(cur, t)]
            missing = [t for t in TABLES_TO_RESET if t not in present]
            if missing:
                print(f"AVISO: tablas inexistentes (se saltean): {missing}")
                print("  (si faltan carry_positions/carry_snapshots, correr "
                      "'alembic upgrade head' antes)\n")

            print("--- Conteos antes ---")
            before = {}
            for tbl in present:
                cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                before[tbl] = cur.fetchone()[0]
                print(f"  {tbl:<25} {before[tbl]:>8,} rows")

            if args.dry_run:
                print(f"\nDRY-RUN: se borrarían {sum(before.values()):,} rows. No se ejecuta.")
                return

            print("\n--- TRUNCATE ---")
            for tbl in present:
                cur.execute(f"TRUNCATE TABLE {tbl} RESTART IDENTITY CASCADE")
                print(f"  TRUNCATE {tbl} -> OK")

            print("\n--- Conteos después ---")
            for tbl in present:
                cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                n = cur.fetchone()[0]
                print(f"  {tbl:<25} {n:>8,} rows  [{'OK' if n == 0 else 'FAIL'}]")

        conn.commit()
        print("\nCommit OK.")
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Listo.")


if __name__ == "__main__":
    main()
