"""
Rellena signals / vol_scale / realized_vol en las filas viejas de
trend_snapshots que quedaron en NULL.

El porque (bug arreglado el 02/09/2026 en src/trend/loop.py):
  El loop decide una vez por dia y toma 23 snapshots mas "para el grafico".
  Esos 23 se tomaban SIN pasarle la decision, asi que 607 de 644 filas (94%)
  quedaron con esas tres columnas vacias. Todo lo que lee "el ultimo snapshot"
  —el latido semanal de Telegram y el panel "Donde esta la plata?" de Grafana—
  mostraba `COMPRADO en ?` en lugar de `COMPRADO en BTC, ETH`.

Como se rellena, sin inventar nada:
  Para cada snapshot se busca la ULTIMA fila de trend_signals con timestamp
  anterior o igual. Esa es, literalmente, la decision que estaba vigente en ese
  momento: entre decisiones el estado no cambia, solo se mueven los precios.
  Los snapshots anteriores a la primera decision quedan en NULL a proposito
  (ahi no habia decision vigente que arrastrar).

  El formato de `signals` se respeta tal como lo escribe portfolio.snapshot():
  los simbolos con senal encendida, separados por coma. trend_signals guarda
  "SYM=SI,SYM=NO", asi que hay que traducir.

Idempotente: solo toca filas con signals IS NULL. Una segunda corrida no
encuentra nada que hacer.

Uso:
    .venv/Scripts/python.exe migrations/data/2026_09_02_backfill_trend_snapshot_decisions.py --dry-run
    .venv/Scripts/python.exe migrations/data/2026_09_02_backfill_trend_snapshot_decisions.py --target=vps
"""

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

import psycopg  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")


def connect(target: str) -> psycopg.Connection:
    port = 5433 if target == "vps" else int(os.getenv("POSTGRES_PORT", "5432"))
    return psycopg.connect(
        host="localhost",
        port=port,
        dbname=os.getenv("POSTGRES_DB", "alpha_bot"),
        user=os.getenv("POSTGRES_USER", "postgres"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def solo_encendidas(signals_raw: str) -> str:
    """"BTC=SI,ETH=NO" -> "BTC" (el formato que usa portfolio.snapshot)."""
    if not signals_raw:
        return ""
    encendidas = []
    for parte in signals_raw.split(","):
        if "=" not in parte:
            continue
        simbolo, valor = parte.rsplit("=", 1)
        if valor.strip().upper() == "SI":
            encendidas.append(simbolo.strip())
    return ",".join(encendidas)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=["local", "vps"], default="local")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    with connect(args.target) as conn:
        cur = conn.cursor()

        total, sin_datos = cur.execute(
            "SELECT COUNT(*), COUNT(*) FILTER (WHERE signals IS NULL) "
            "FROM trend_snapshots").fetchone()
        print(f"[{args.target}] trend_snapshots: {total} filas, "
              f"{sin_datos} sin decision ({sin_datos / total * 100:.1f}%)"
              if total else f"[{args.target}] trend_snapshots vacia")
        if not sin_datos:
            print("Nada que hacer.")
            return 0

        # La decision vigente de cada snapshot: la ultima anterior o igual.
        filas = cur.execute(
            """
            SELECT s.id, d.signals, d.vol_scale, d.realized_vol
            FROM trend_snapshots s
            JOIN LATERAL (
                SELECT signals, vol_scale, realized_vol
                FROM trend_signals g
                WHERE g.timestamp <= s.timestamp AND g.is_paper = s.is_paper
                ORDER BY g.timestamp DESC
                LIMIT 1
            ) d ON TRUE
            WHERE s.signals IS NULL
            """).fetchall()

        print(f"Con decision vigente encontrada: {len(filas)}")
        print(f"Sin decision previa (quedan en NULL): {sin_datos - len(filas)}")
        if filas:
            ejemplo = filas[0]
            print(f"  ejemplo -> id={ejemplo[0]} signals='{solo_encendidas(ejemplo[1])}' "
                  f"vol_scale={ejemplo[2]}")

        if args.dry_run:
            print("\n--dry-run: no se escribio nada.")
            return 0

        # Un solo UPDATE, no 607: este script se corre contra el VPS a traves de
        # un tunel SSH, donde cada round-trip cuesta. La traduccion de
        # "SYM=SI,SYM=NO" a "SYM" se hace en Python y se manda como lista.
        datos = [(fid, solo_encendidas(sig), vs, rv)
                 for fid, sig, vs, rv in filas]
        cur.executemany(
            "UPDATE trend_snapshots SET signals=%s, vol_scale=%s, realized_vol=%s "
            "WHERE id=%s AND signals IS NULL",
            [(sig, vs, rv, fid) for fid, sig, vs, rv in datos])
        conn.commit()

        restantes = cur.execute(
            "SELECT COUNT(*) FROM trend_snapshots WHERE signals IS NULL").fetchone()[0]
        print(f"\nListo. Filas actualizadas: {len(filas)} | siguen en NULL: {restantes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
