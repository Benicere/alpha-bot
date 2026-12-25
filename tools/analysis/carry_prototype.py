"""
EXP-03 — Prototipo de carry delta-neutral (long spot + short perp).

NO predice funding: lo cobra. Simula la estrategia ingenua pre-registrada en
reports/experimentos/03_carry_delta_neutral.md:

  - Estar SIEMPRE en el par con mayor funding acumulado de los ultimos 30 dias.
  - Rebalancear solo cuando el lider cambia Y la mejora proyectada (diferencia
    de funding 30d, anualizada al horizonte de 30 dias) supera el costo de
    rotacion (4 patas: cerrar spot+perp, abrir spot+perp).
  - Capital delta-neutral: el short perp cobra el funding positivo; el long
    spot anula el riesgo direccional. El PnL direccional es ~0 por construccion
    y aca se modela como exactamente 0 (la base spot-perp se ignora — eso hace
    al prototipo OPTIMISTA y esta asumido en el pre-registro).

Costos (honestos, por rotacion completa):
  - 2 patas perp:  2 x (taker 0.05% + slippage 0.02%) = 0.14%
  - 2 patas spot:  2 x (taker spot 0.10% + slippage 0.02%) = 0.24%
  - Total rotacion: 0.38% del notional. La primera entrada cuesta media
    rotacion (0.19%) y la salida final otra media.

Solo lee la DB (funding_rates settled verificado). No toca el bot.

Uso:
  .venv/Scripts/python.exe -m tools.analysis.carry_prototype
"""

from __future__ import annotations

import asyncio
import sys
from datetime import timedelta

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import pandas as pd

from src.config import load_config
from src import db
from src import pairs as pair_registry

LOOKBACK_DAYS = 30
ROTATION_COST = 0.0038   # 4 patas (ver docstring)
HALF_ROTATION = ROTATION_COST / 2


async def _load_funding() -> pd.DataFrame:
    rows = await db.fetch_all(
        "SELECT symbol, timestamp, rate FROM funding_rates "
        "WHERE symbol = ANY(%s) ORDER BY timestamp",
        (pair_registry.approved(),),
    )
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df


def simulate(df: pd.DataFrame) -> pd.DataFrame:
    """Devuelve un DataFrame por evento de funding con el estado de la cartera."""
    # Pivot: filas = timestamps de settlement, columnas = simbolos
    wide = df.pivot_table(index="timestamp", columns="symbol", values="rate")
    # Funding acumulado 30d por par (ventana temporal, no de filas — los pares
    # nuevos tienen menos lecturas y eso esta bien: compiten con lo que tienen)
    cum30 = wide.rolling(f"{LOOKBACK_DAYS}D").sum()

    held: str | None = None
    equity = 1.0  # capital normalizado
    events = []
    rotations = 0

    for ts, row in wide.iterrows():
        ranks = cum30.loc[ts].dropna()
        if ranks.empty:
            continue
        leader = ranks.idxmax()
        leader_30d = ranks.max()

        if held is None:
            if leader_30d > 0:
                held = leader
                equity *= 1 - HALF_ROTATION
                rotations += 1
        elif leader != held:
            # Mejora proyectada: diferencia de funding 30d entre lider y holding,
            # asumiendo que la diferencia persiste otros 30 dias.
            edge_gain = leader_30d - ranks.get(held, 0.0)
            if edge_gain > ROTATION_COST:
                held = leader
                equity *= 1 - ROTATION_COST
                rotations += 1

        if held is not None:
            r = row.get(held)
            if pd.notna(r):
                # El short perp COBRA funding positivo y PAGA el negativo
                equity *= 1 + r
            # Salirse si el carry del holding se dio vuelta con fuerza
            if ranks.get(held, 0.0) < 0:
                equity *= 1 - HALF_ROTATION
                held = None

        events.append({"timestamp": ts, "equity": equity,
                       "held": held, "rotations": rotations})

    return pd.DataFrame(events).set_index("timestamp")


def report(track: pd.DataFrame) -> None:
    print(f"\n{'AÑO':<6} {'APY neto':>9} {'rotaciones':>11} {'maxDD':>7}")
    print("-" * 38)
    yearly = []
    for year, g in track.groupby(track.index.year):
        if len(g) < 90:  # menos de un mes de datos: no es un anio evaluable
            continue
        start, end = g["equity"].iloc[0], g["equity"].iloc[-1]
        frac_year = (g.index[-1] - g.index[0]) / timedelta(days=365)
        apy = (end / start) ** (1 / max(frac_year, 0.1)) - 1
        peak = g["equity"].cummax()
        maxdd = ((g["equity"] - peak) / peak).min()
        rots = g["rotations"].iloc[-1] - g["rotations"].iloc[0]
        yearly.append(apy)
        print(f"{year:<6} {apy * 100:>8.2f}% {rots:>11} {maxdd * 100:>6.2f}%")

    if yearly:
        med = sorted(yearly)[len(yearly) // 2]
        print("-" * 38)
        print(f"APY mediano: {med * 100:.2f}% | peor año: {min(yearly) * 100:.2f}%")
        print("\nCriterio pre-registrado: mediana >= 8% Y ningun año < 0%")
        ok = med >= 0.08 and min(yearly) >= 0.0
        print(f"VEREDICTO PRELIMINAR: {'PASA' if ok else 'MUERTO'}")


async def main():
    cfg = load_config()
    await db.init_pool(cfg)
    try:
        df = await _load_funding()
    finally:
        await db.close_pool()
    print(f"Funding: {len(df):,} filas, {df['symbol'].nunique()} pares, "
          f"{df['timestamp'].min().date()} -> {df['timestamp'].max().date()}")
    track = simulate(df)
    report(track)


if __name__ == "__main__":
    asyncio.run(main())
