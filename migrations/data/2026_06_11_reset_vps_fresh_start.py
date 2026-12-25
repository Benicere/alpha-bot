"""
Reset COMPLETO del estado de trading del VPS para el fresh start post-campania
del 10-11/06/2026: el primer arranque del bot con TODAS las fuentes de verdad
corregidas y la config derivada de ellas.

Contexto (auditoria integral 10/06/2026 + campania de re-derivacion):
La auditoria encontro 3 hallazgos graves que invalidaban los numeros de
referencia y ensuciaban el experimento en curso: (1) el backtest tenia el SL
desactivado durante el min_hold, (2) el collector vivo guardaba PREDICCIONES
de funding en vez de tasas liquidadas, (3) el Monte Carlo del sizing inclua
SHORTs fantasma. Decision del autor: NO parchear el experimento defectuoso —
corregir primero todas las fuentes (codigo + datos), re-derivar parametros,
universo de pares y whitelist sobre la base corregida, y recien entonces
arrancar el VPS de cero con DB virgen de estado de trading.

Que TRUNCA (estado de trading, arranca de cero):
  trades, signals, signal_rankings, portfolio_snapshots, frozen_pairs,
  circuit_breaker_state, healthcheck_alerts, benchmarks, live_prices.

Que NO toca (datos de mercado e infra — se reparan/actualizan aparte):
  funding_rates  -> reparar con migrations/data/2026_06_10_repair_funding_predicted_rows.py
  candles        -> completar con tools/ops/backfill_extended.py --candles-only
  open_interest, liquidations, monitored_pairs, sweep_results, alembic_version.

Orden de ejecucion previsto EN EL VPS (documentado tambien en ROADMAP):
  1. sudo systemctl stop alpha-bot
  2. pg_dump de backup
  3. Deploy del codigo nuevo (scp src/ tools/ config/ migrations/)
  4. Este script (--dry-run primero)
  5. Reparacion de funding + backfill de candles para la whitelist nueva
  6. sudo systemctl start alpha-bot + verificacion (status, healthcheck)

Idempotente: TRUNCATE sobre tablas vacias es no-op.

Uso:
    .venv/bin/python migrations/data/2026_06_11_reset_vps_fresh_start.py --dry-run
    .venv/bin/python migrations/data/2026_06_11_reset_vps_fresh_start.py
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
    "trades",
    "signals",
    "signal_rankings",
    "portfolio_snapshots",
    "frozen_pairs",
    "circuit_breaker_state",
    "healthcheck_alerts",
    "benchmarks",
    # live_prices tambien: si la whitelist cambio, quedaban precios zombies
    # de pares que el bot ya no opera (leccion del reset del 28/05 con
    # benchmarks). El bot la repuebla solo en el primer ciclo.
    "live_prices",
]


def connect() -> psycopg.Connection:
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "alpha_bot"),
        user=os.getenv("POSTGRES_USER", "postgres"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    print(f"[{datetime.now().strftime('%H:%M:%S')}] dry_run={args.dry_run}")
    print(f"Tablas a resetear: {len(TABLES_TO_RESET)}\n")

    with connect() as conn:
        with conn.cursor() as cur:
            print("--- Conteos antes ---")
            counts_before = {}
            for tbl in TABLES_TO_RESET:
                cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                n = cur.fetchone()[0]
                counts_before[tbl] = n
                print(f"  {tbl:<25} {n:>8,} rows")

            if args.dry_run:
                total = sum(counts_before.values())
                print(f"\nDRY-RUN: se borrarian {total:,} rows en total. No se ejecuta TRUNCATE.")
                return

            print("\n--- Ejecutando TRUNCATE ---")
            for tbl in TABLES_TO_RESET:
                cur.execute(f"TRUNCATE TABLE {tbl} RESTART IDENTITY CASCADE")
                print(f"  TRUNCATE {tbl} -> OK")

            print("\n--- Conteos despues ---")
            for tbl in TABLES_TO_RESET:
                cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                n = cur.fetchone()[0]
                marker = "OK" if n == 0 else "FAIL"
                print(f"  {tbl:<25} {n:>8,} rows  [{marker}]")

        conn.commit()
        print("\nCommit OK.")

    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Listo.")


if __name__ == "__main__":
    main()
