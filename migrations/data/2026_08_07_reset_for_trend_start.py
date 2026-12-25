"""
Reset para arrancar el experimento de TREND FOLLOWING (07/08/2026).

Qué hace:
  1. ARCHIVA el carry en su caja: carry_positions/carry_snapshots pasan a
     carry_*_54d (Mandamiento 11: antes de borrar, archivar). El experimento
     del 13/06 al 07/08 queda consultable para siempre.
  2. VACÍA el estado de todas las estrategias (trend, carry y funding).
  3. NO TOCA los datos de mercado: candles, funding_rates, open_interest,
     liquidations y monitored_pairs quedan intactos. Son caros de volver a
     bajar y son la materia prima de la señal — borrarlos dejaría al bot sin
     media móvil de 200 días durante 200 días.

Idempotente: si las tablas archivo ya existen, no las pisa.

Uso:
  .venv/Scripts/python.exe -m migrations.data.2026_08_07_reset_for_trend_start --dry-run
  .venv/Scripts/python.exe -m migrations.data.2026_08_07_reset_for_trend_start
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

SUFIJO = "54d"
A_ARCHIVAR = ["carry_positions", "carry_snapshots"]

# Estado de las estrategias: se vacía. Los datos de mercado NO están acá.
A_VACIAR = [
    "trend_trades", "trend_snapshots", "trend_signals",
    "carry_positions", "carry_snapshots",
    "trades", "signals", "signal_rankings", "portfolio_snapshots",
    "benchmarks", "frozen_pairs", "circuit_breaker_state", "healthcheck_alerts",
]

NO_TOCAR = ["candles", "funding_rates", "open_interest", "liquidations",
            "monitored_pairs"]


async def existe(tabla: str) -> bool:
    r = await db.fetch_one(
        "SELECT to_regclass(%s) IS NOT NULL AS x", (f"public.{tabla}",))
    return bool(r and r["x"])


async def contar(tabla: str) -> int:
    if not await existe(tabla):
        return -1
    r = await db.fetch_one(f"SELECT COUNT(*) AS n FROM {tabla}")
    return int(r["n"])


async def run(dry: bool):
    cfg = load_config()
    await db.init_pool(cfg)
    try:
        print(f"{'=' * 66}\n{'DRY RUN — no se toca nada' if dry else 'EJECUTANDO'}\n{'=' * 66}")

        print("\nDatos de mercado (NO se tocan):")
        for t in NO_TOCAR:
            n = await contar(t)
            print(f"  {t:22} {n:>10,}" if n >= 0 else f"  {t:22} (no existe)")

        print("\n1) Archivar el carry en su caja:")
        for t in A_ARCHIVAR:
            n = await contar(t)
            destino = f"{t}_{SUFIJO}"
            if n <= 0:
                print(f"  {t:22} vacía o inexistente -> nada que archivar")
                continue
            if await existe(destino):
                print(f"  {t:22} -> {destino} YA EXISTE, se respeta")
                continue
            print(f"  {t:22} -> {destino} ({n:,} filas)")
            if not dry:
                await db.execute(f"CREATE TABLE {destino} AS SELECT * FROM {t}")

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
              if dry else "Reset aplicado. El bot arranca con la hoja en blanco.")
    finally:
        await db.close_pool()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    asyncio.run(run(ap.parse_args().dry_run))
