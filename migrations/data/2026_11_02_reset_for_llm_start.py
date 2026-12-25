"""
Reset para arrancar el experimento del TRADER DEEPSEEK (02/11/2026).

Qué hace:
  1. ARCHIVA el trend following en su caja: trend_trades, trend_snapshots y
     trend_signals pasan a trend_*_87d (Mandamiento 11: antes de borrar,
     archivar). Los 87 días del 07/08 al 02/11 quedan consultables para siempre,
     y el tablero archivado (localhost:3013) lee de ahí.
  2. VACÍA el estado de las estrategias: las del trend (ya archivadas) y las del
     trader DeepSeek, por si quedó algo de una prueba.
  3. NO TOCA los datos de mercado (candles, funding_rates, open_interest,
     liquidations, monitored_pairs) ni slo_samples: la salud del bot es una sola
     historia aunque cambie la estrategia.

Idempotente: si ya existe alguna tabla archivo, el reset ya se aplicó y no hace
NADA. Volver a vaciar borraría lo que se juntó después (el experimento DeepSeek
entero, o filas del trend que nunca entraron al archivo), que es justo lo que el
Mandamiento 11 prohíbe. Si una tabla no existe (la base local sin la migración
nueva, por ejemplo), la saltea.

Uso:
  .venv/Scripts/python.exe -m migrations.data.2026_11_02_reset_for_llm_start --dry-run
  .venv/Scripts/python.exe -m migrations.data.2026_11_02_reset_for_llm_start
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.utils.compat import patch_event_loop
patch_event_loop()

from src import db
from src.config import load_config

SUFIJO = "87d"
A_ARCHIVAR = ["trend_trades", "trend_snapshots", "trend_signals"]

A_VACIAR = [
    "trend_trades", "trend_snapshots", "trend_signals",
    "llm_trades", "llm_snapshots", "llm_decisiones", "llm_predicciones",
    "llm_pendientes", "healthcheck_alerts",
]

NO_TOCAR = ["candles", "funding_rates", "open_interest", "liquidations",
            "monitored_pairs", "slo_samples"]


async def existe(tabla: str) -> bool:
    r = await db.fetch_one(
        "SELECT to_regclass(%s) IS NOT NULL AS x", (f"public.{tabla}",))
    return bool(r and r["x"])


async def contar(tabla: str) -> int:
    if not await existe(tabla):
        return -1
    r = await db.fetch_one(f"SELECT COUNT(*) AS n FROM {tabla}")
    return int(r["n"]) if r else 0


async def run(dry: bool):
    cfg = load_config()
    await db.init_pool(cfg)
    try:
        print(f"{'=' * 66}\n{'DRY RUN — no se toca nada' if dry else 'EJECUTANDO'}\n{'=' * 66}")

        print("\nDatos de mercado y salud (NO se tocan):")
        for t in NO_TOCAR:
            n = await contar(t)
            print(f"  {t:22} {n:>10,}" if n >= 0 else f"  {t:22} (no existe)")

        ya = [f"{t}_{SUFIJO}" for t in A_ARCHIVAR if await existe(f"{t}_{SUFIJO}")]
        if ya:
            print(f"\nYa aplicado: existen {', '.join(ya)}. No se toca nada.")
            return

        print("\n1) Archivar el trend en su caja:")
        for t in A_ARCHIVAR:
            n = await contar(t)
            destino = f"{t}_{SUFIJO}"
            if n <= 0:
                print(f"  {t:22} vacía o inexistente -> nada que archivar")
                continue
            print(f"  {t:22} -> {destino} ({n:,} filas)")
            if not dry:
                await db.execute(f"CREATE TABLE {destino} AS SELECT * FROM {t}")
                copiadas = await contar(destino)
                if copiadas != n:
                    raise SystemExit(f"ABORTO: {destino} tiene {copiadas} filas y {t} "
                                     f"tenía {n}. No se vacía nada.")

        print("\n2) Vaciar el estado de las estrategias:")
        for t in A_VACIAR:
            n = await contar(t)
            if n < 0:
                print(f"  {t:22} (no existe)")
                continue
            print(f"  {t:22} {n:>8,} filas -> 0")
            if not dry:
                await db.execute(f"TRUNCATE TABLE {t} RESTART IDENTITY CASCADE")

        print(f"\n{'=' * 66}")
        print("DRY RUN terminado. Volvé a correrlo sin --dry-run para aplicar."
              if dry else "Reset aplicado. El trader DeepSeek arranca con la hoja en blanco.")
    finally:
        await db.close_pool()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    asyncio.run(run(ap.parse_args().dry_run))
