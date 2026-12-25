"""
Limpieza de candles: eliminar pares NO aprobados.

Contexto:
La tabla candles arrastraba ~744k rows de 68 pares no aprobados (memes recién listados,
tokenized stocks, manipulados confirmados). El bot solo lee candles para los símbolos
de sus posiciones abiertas (todos pertenecen a la whitelist), por lo que esta limpieza
no afecta runtime.

Idempotente: correrlo dos veces no rompe nada (solo borra lo que no esté en KEEP).

Uso:
    .venv/Scripts/python.exe migrations/data/2026_05_01_clean_candles.py --target=local
    .venv/Scripts/python.exe migrations/data/2026_05_01_clean_candles.py --target=vps
    .venv/Scripts/python.exe migrations/data/2026_05_01_clean_candles.py --target=vps --dry-run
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

BACKUP_TABLE = "candles_backup_20260501"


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
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-backup", action="store_true",
                        help="Saltar la creación de la tabla backup (NO recomendado).")
    args = parser.parse_args()

    keep = sorted(set(pair_registry.approved()) | set(pair_registry.whitelist()))
    print(f"[{datetime.now().strftime('%H:%M:%S')}] target={args.target} dry_run={args.dry_run}")
    print(f"Pares a mantener ({len(keep)})")

    with connect(args.target) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM candles")
            total_before = cur.fetchone()[0]
            cur.execute(
                "SELECT COUNT(*) FROM candles WHERE symbol != ALL(%s)",
                (keep,),
            )
            to_delete = cur.fetchone()[0]
            print(f"\ncandles total: {total_before:,}")
            print(f"Rows con simbolo NO aprobado: {to_delete:,}")

            if to_delete == 0:
                print("Nada que limpiar. Salgo.")
                return

            if args.dry_run:
                print("DRY-RUN: no toco nada.")
                return

            if not args.no_backup:
                cur.execute(f"DROP TABLE IF EXISTS {BACKUP_TABLE}")
                cur.execute(
                    f"CREATE TABLE {BACKUP_TABLE} AS "
                    "SELECT * FROM candles WHERE symbol != ALL(%s)",
                    (keep,),
                )
                cur.execute(f"SELECT COUNT(*) FROM {BACKUP_TABLE}")
                backed = cur.fetchone()[0]
                print(f"Backup creado en {BACKUP_TABLE}: {backed:,} rows")

            cur.execute("DELETE FROM candles WHERE symbol != ALL(%s)", (keep,))
            deleted = cur.rowcount
            print(f"DELETE: {deleted:,} rows eliminadas")

            cur.execute("SELECT COUNT(*) FROM candles")
            print(f"Total post-limpieza: {cur.fetchone()[0]:,}")
        conn.commit()
    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] OK")


if __name__ == "__main__":
    main()
