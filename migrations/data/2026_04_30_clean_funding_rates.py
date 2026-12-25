"""
Limpieza de funding_rates: eliminar pares NO aprobados.

Contexto:
La tabla funding_rates tenía 86 pares distintos, varios contaminados (ARIA, SIREN, RIVER,
tokenized stocks tipo TSLA/PAXG, memes recién listados como MAGMA/NOM/RAVE/etc.). Esto
inflaba/desinflaba los percentiles globales que usa la estrategia. La fuente de verdad de
qué pares son válidos vive en config/pairs.yaml (lista `approved`), unión con la whitelist
activa.

Este script aplica retroactivamente lo que se ejecutó manualmente en VPS el 30/04/2026
durante una sesión de cleanup. Idempotente: correrlo dos veces no rompe nada.

Uso:
    .venv/Scripts/python.exe migrations/data/2026_04_30_clean_funding_rates.py --target=local
    .venv/Scripts/python.exe migrations/data/2026_04_30_clean_funding_rates.py --target=vps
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

BACKUP_TABLE = "funding_rates_backup_20260430"


def connect(target: str) -> psycopg.Connection:
    port = 5433 if target == "vps" else 5432
    return psycopg.connect(
        host="localhost",
        port=port,
        dbname=os.getenv("POSTGRES_DB", "alpha_bot"),
        user=os.getenv("POSTGRES_USER", "postgres"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["local", "vps"], default="local")
    parser.add_argument("--dry-run", action="store_true", help="Solo imprime conteos, no toca nada.")
    args = parser.parse_args()

    keep = sorted(set(pair_registry.approved()) | set(pair_registry.whitelist()))
    print(f"[{datetime.now().strftime('%H:%M:%S')}] target={args.target} dry_run={args.dry_run}")
    print(f"Pares a mantener ({len(keep)}): {keep}")

    with connect(args.target) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM funding_rates")
            total_before = cur.fetchone()[0]

            cur.execute(
                "SELECT COUNT(*) FROM funding_rates WHERE symbol != ALL(%s)",
                (keep,),
            )
            to_delete = cur.fetchone()[0]

            print(f"\nfunding_rates total actual: {total_before:,}")
            print(f"Rows con símbolo NO aprobado: {to_delete:,}")

            if to_delete == 0:
                print("Nada que limpiar. Salgo.")
                return

            if args.dry_run:
                print("DRY-RUN: no toco nada.")
                return

            # Backup (idempotente)
            cur.execute(f"DROP TABLE IF EXISTS {BACKUP_TABLE}")
            cur.execute(
                f"CREATE TABLE {BACKUP_TABLE} AS "
                "SELECT * FROM funding_rates WHERE symbol != ALL(%s)",
                (keep,),
            )
            cur.execute(f"SELECT COUNT(*) FROM {BACKUP_TABLE}")
            backed_up = cur.fetchone()[0]
            print(f"Backup creado en {BACKUP_TABLE}: {backed_up:,} rows")

            # DELETE
            cur.execute("DELETE FROM funding_rates WHERE symbol != ALL(%s)", (keep,))
            deleted = cur.rowcount
            print(f"DELETE: {deleted:,} rows eliminadas")

            cur.execute("SELECT COUNT(*) FROM funding_rates")
            total_after = cur.fetchone()[0]
            print(f"Total post-limpieza: {total_after:,}")

        conn.commit()

    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] OK")


if __name__ == "__main__":
    main()
