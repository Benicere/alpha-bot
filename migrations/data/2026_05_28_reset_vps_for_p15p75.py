"""
Resetea la DB del VPS para arrancar el paper trading con config P15/P75.

Contexto:
El experimento del VPS del 15/04 al 28/05 corrio con P15/P97 (config vieja con
look-ahead bias en el sweep). Resultado: PF=0.86, 0 SHORTs, equity $935.88.
El autor decidio resetear y arrancar con la config del sweep estricto P15/P75 PF=1.48.

Antes de correr este script:
  1. Bot debe estar parado (`sudo systemctl stop alpha-bot`).
  2. Backup del VPS debe existir (`pg_dump | gzip > ~/backup_pre_reset_*.sql.gz`).
  3. La DB LOCAL debe tener el espejo final del experimento archivado
     en tablas `*_42d` via `2026_05_28_archive_42d_experiment_local.py`.

Tablas que se TRUNCATE-an (live trading state, reseteo a cero):
  - trades
  - signals
  - signal_rankings
  - portfolio_snapshots
  - frozen_pairs
  - circuit_breaker_state
  - healthcheck_alerts

Tablas que NO se tocan (datos de mercado o infra, reutilizables):
  funding_rates, candles, open_interest, liquidations, monitored_pairs,
  benchmarks, sweep_results, live_prices, alembic_version.

Diferencia con el script de LOCAL (`2026_05_28_archive_42d_experiment_local.py`):
  - LOCAL archiva en `*_42d` y borra del live.
  - VPS solo borra (no archiva). La copia archivada vive en LOCAL.

Idempotente: TRUNCATE en tablas ya vacias es no-op.

Uso (desde el VPS):
    .venv/bin/python migrations/data/2026_05_28_reset_vps_for_p15p75.py --dry-run
    .venv/bin/python migrations/data/2026_05_28_reset_vps_for_p15p75.py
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
    # benchmarks no estaba en la version original, pero al re-arrancar el bot con
    # balance inicial nuevo, las lineas Hold BTC/ETH de Grafana arrastraban
    # historia vieja y daban un grafico raro (la linea de Bot Equity arrancaba
    # nueva pero las otras dos venian de antes). Agregado el 29/05/2026.
    "benchmarks",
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
