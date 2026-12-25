"""
Restauracion parcial de signals/signal_rankings/portfolio_snapshots/benchmarks del 01/05/2026.

Contexto:
Durante un cleanup de las 2 posiciones abiertas, por error se borraron tambien los
signals/rankings/snapshots/benchmarks del 01/05 que se generaron con la formula nueva
entre 13:44 y 19:36 UTC (~6 horas de datos del experimento A/B).

Este script extrae del backup pg_dump (alpha_bot_pre_deploy_20260501_1034.sql.gz)
los rows del 01/05 y los re-inserta. Solo recupera hasta las 13:34 UTC (timestamp del backup).
Lo posterior se perdio definitivamente.

Uso:
    .venv/Scripts/python.exe migrations/data/2026_05_01_restore_partial_signals.py --target=vps
"""

import argparse
import gzip
import os
import re
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

TABLES = ["signals", "signal_rankings", "portfolio_snapshots", "benchmarks"]
COPY_RE = re.compile(r"^COPY public\.(\w+) \(([^)]+)\) FROM stdin;")


def connect(target: str) -> psycopg.Connection:
    port = 5433 if target == "vps" else 5432
    return psycopg.connect(
        host="localhost",
        port=port,
        dbname=os.getenv("POSTGRES_DB", "alpha_bot"),
        user=os.getenv("POSTGRES_USER", "postgres"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def extract_rows(dump_path: Path) -> dict[str, dict]:
    """Extrae rows del 01/05 de cada tabla afectada."""
    with gzip.open(dump_path, "rt", encoding="utf-8") as f:
        lines = f.readlines()

    out = {}
    i = 0
    while i < len(lines):
        m = COPY_RE.match(lines[i])
        if m and m.group(1) in TABLES:
            tbl = m.group(1)
            cols = [c.strip().strip('"') for c in m.group(2).split(",")]
            ts_idx = cols.index("timestamp")
            i += 1
            block_rows = []
            while i < len(lines) and lines[i].strip() != "\\.":
                parts = lines[i].rstrip("\n").split("\t")
                if len(parts) > ts_idx and parts[ts_idx].startswith("2026-05-01"):
                    block_rows.append(parts)
                i += 1
            if block_rows:
                if tbl not in out:
                    out[tbl] = {"cols": cols, "rows": []}
                out[tbl]["rows"].extend(block_rows)
        i += 1
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["local", "vps"], default="vps")
    parser.add_argument("--dump", default="/tmp/dump.sql.gz",
                        help="Ruta al .sql.gz del backup")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    dump_path = Path(args.dump)
    if not dump_path.exists():
        sys.exit(f"ERROR: dump no encontrado en {dump_path}")

    print(f"Leyendo dump {dump_path}...")
    extracted = extract_rows(dump_path)
    for tbl in TABLES:
        n = len(extracted.get(tbl, {}).get("rows", []))
        print(f"  {tbl}: {n} rows del 01/05")

    if args.dry_run:
        print("DRY-RUN: salgo sin escribir.")
        return

    with connect(args.target) as conn:
        cur = conn.cursor()
        for tbl, data in extracted.items():
            if not data["rows"]:
                continue
            cols_full = data["cols"]
            # Excluir id (autogenerado) y created_at (DEFAULT NOW)
            keep_cols = [c for c in cols_full if c not in ("id", "created_at")]
            keep_idx = [cols_full.index(c) for c in keep_cols]

            # Verificar idempotencia: cuantos del 01/05 ya estan en destino
            cur.execute(
                f"SELECT COUNT(*) FROM {tbl} WHERE timestamp >= '2026-05-01' AND timestamp < '2026-05-02'"
            )
            already = cur.fetchone()[0]
            if already > 0:
                print(f"  {tbl}: ya tiene {already} rows del 01/05, salto.")
                continue

            cols_quoted = ", ".join(f'"{c}"' if c == "timestamp" else c for c in keep_cols)
            placeholders = ", ".join(["%s"] * len(keep_cols))
            sql = f"INSERT INTO {tbl} ({cols_quoted}) VALUES ({placeholders})"

            inserted = 0
            for parts in data["rows"]:
                vals = []
                for i in keep_idx:
                    v = parts[i]
                    vals.append(None if v == "\\N" else v)
                cur.execute(sql, vals)
                inserted += 1
            print(f"  {tbl}: {inserted} rows insertados")

        conn.commit()
    print("OK")


if __name__ == "__main__":
    main()
