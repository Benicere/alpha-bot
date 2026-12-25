"""
Resetea la DB del VPS para arrancar el paper trading con config P12 long-only.

Contexto:
El experimento del VPS del 29/05 al 04/06 corrio 9 dias con P15/P75 (LONG+SHORT,
sweep estricto del 28/05). 9 dias y 23 trades NO son muestra estadisticamente
relevante — no se saco ninguna conclusion de produccion de ese periodo. Mientras
corria, el analisis offline (sweeps long-only + split temporal + stress tests del
04/06) mostro que la estrategia long-only es claramente superior: sacar el SHORT
subio el PF de ~1.33 a ~1.75 y bajo el drawdown a la mitad, con edge estable entre
2020-2022 y 2023-2026. El autor decidio cortar el experimento de 9 dias y arrancar
limpio con P12 lb4 SL1.5 TP10 H48 long-only + sizing 30%.

Por que se cambio de P15/P75 a P12 long-only (resumen):
  - P15/P75 era LONG+SHORT. El split temporal del 04/06 mostro que el lado SHORT
    no aporta edge estable (se fugaba al borde del grid, distinto optimo en cada
    periodo). Sacarlo limpio el edge.
  - Entre P10/P12/P15 long-only, se eligio P12 por ESTABILIDAD: su PF SUBE en el
    periodo reciente (1.61 agregado -> 1.75 en 2023-2026) y tiene el PF_std mas
    bajo (0.93). No por el delta de PF puntual (que cae dentro del ruido).
  - lb4 (32h) y TP10 ganaron en el sweep (antes lb3/TP8).
  - Sizing bajado de 50% efectivo a 30% (cap real en compute_stake) para meter el
    drawdown real dentro de tolerancia.
  Detalle completo en docs/guia_alpha_bot.tex y CLAUDE.md.

Antes de correr este script:
  1. Bot debe estar parado (`sudo systemctl stop alpha-bot`).
  2. Backup del VPS debe existir (backups/backup_pre_reset_9d_*.sql.gz).
  3. La DB LOCAL debe tener el espejo del experimento archivado en tablas `*_9d`.

Tablas que se TRUNCATE-an (live trading state, reseteo a cero):
  trades, signals, signal_rankings, portfolio_snapshots, frozen_pairs,
  circuit_breaker_state, healthcheck_alerts, benchmarks.

Tablas que NO se tocan (datos de mercado o infra, reutilizables):
  funding_rates, candles, open_interest, liquidations, monitored_pairs,
  sweep_results, live_prices, alembic_version.

Idempotente: TRUNCATE en tablas ya vacias es no-op.

Uso (desde el VPS):
    .venv/bin/python migrations/data/2026_06_04_reset_vps_for_p12_longonly.py --dry-run
    .venv/bin/python migrations/data/2026_06_04_reset_vps_for_p12_longonly.py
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
