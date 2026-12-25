"""
ALT-02 — Backtest del arbitraje de funding entre exchanges (Binance vs Bybit).

Estrategia ingenua PRE-REGISTRADA (REGISTRO.md):
  por par, en cada settlement, si |diferencial de funding acumulado 30d| supera
  el costo de rotación, estar short en el exchange caro / long en el barato.
  Salir cuando el diferencial 30d se invierte o cae bajo el costo.

PnL por settlement con posición activa: |funding_caro - funding_barato|
aplicado al notional (el short cobra el funding del caro, el long paga el del
barato). Delta = 0 (mismo activo en los dos lados).

Costos por rotación: 4 patas perp x (0.05% taker + 0.02% slippage) = 0.28%.
Entrada o salida sola: media rotación (0.14%).

Cada par se simula con su propio capital normalizado (track independiente);
el reporte agrega por año la MEDIA de los pares activos (equal weight) y el
%% del tiempo con oportunidad, que es parte del criterio de muerte.

Uso:
  .venv/Scripts/python.exe Alternativas/02_funding_arb_exchanges/backtest_funding_arb.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd

from src.config import load_config
from src import db

DATA_DIR = Path(__file__).parent / "data"
ROTATION_COST = 4 * (0.0005 + 0.0002)   # 0.28%
HALF_ROT = ROTATION_COST / 2
LOOKBACK = "30D"


async def _load_binance(symbols: list[str]) -> pd.DataFrame:
    cfg = load_config()
    await db.init_pool(cfg)
    try:
        rows = await db.fetch_all(
            "SELECT symbol, timestamp, rate FROM funding_rates "
            "WHERE symbol = ANY(%s) AND timestamp >= '2022-01-01' "
            "ORDER BY symbol, timestamp",
            (symbols,),
        )
    finally:
        await db.close_pool()
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df


def simulate_pair(merged: pd.DataFrame) -> pd.DataFrame:
    """merged: index ts, cols rate_bin, rate_byb. Devuelve track de equity."""
    diff = merged["rate_bin"] - merged["rate_byb"]
    cum30 = diff.rolling(LOOKBACK).sum()
    equity = 1.0
    pos = 0  # +1 = short binance/long bybit (cobra diff>0), -1 al reves, 0 = afuera
    out = []
    for ts in merged.index:
        c = cum30.loc[ts]
        if pd.isna(c):
            out.append((ts, equity, pos))
            continue
        want = 0
        if c > ROTATION_COST:
            want = 1
        elif c < -ROTATION_COST:
            want = -1
        if want != pos:
            if pos == 0 or want == 0:
                equity *= 1 - HALF_ROT
            else:
                equity *= 1 - ROTATION_COST  # flip completo
            pos = want
        if pos != 0:
            d = diff.loc[ts]
            equity *= 1 + pos * d
        out.append((ts, equity, pos))
    return pd.DataFrame(out, columns=["timestamp", "equity", "pos"]).set_index("timestamp")


def main():
    csvs = sorted(DATA_DIR.glob("bybit_funding_*.csv"))
    if not csvs:
        raise SystemExit("Sin datos de Bybit — correr download_bybit_funding.py primero")
    symbols = [f"{p.stem.split('_')[-1]}/USDT:USDT" for p in csvs]
    bin_df = asyncio.run(_load_binance(symbols))

    tracks = {}
    activity = {}
    for path in csvs:
        base = path.stem.split("_")[-1]
        sym = f"{base}/USDT:USDT"
        byb = pd.read_csv(path)
        byb["timestamp"] = pd.to_datetime(byb["timestamp_ms"], unit="ms", utc=True)
        byb["timestamp"] = byb["timestamp"].dt.round("h")  # jitter de ms
        byb = byb.set_index("timestamp")["rate"].astype(float).rename("rate_byb")
        b = bin_df[bin_df["symbol"] == sym].copy()
        if b.empty or len(byb) < 500:
            continue
        b["timestamp"] = b["timestamp"].dt.round("h")
        b = b.set_index("timestamp")["rate"].astype(float).rename("rate_bin")
        merged = pd.concat([b, byb], axis=1, join="inner").dropna()
        if len(merged) < 500:
            continue
        tr = simulate_pair(merged)
        tracks[base] = tr
        activity[base] = (tr["pos"] != 0).mean() * 100

    print(f"{'par':<6} {'%tiempo activo':>14} {'APY total':>10}")
    for base, tr in tracks.items():
        yrs = (tr.index[-1] - tr.index[0]).days / 365
        apy = tr["equity"].iloc[-1] ** (1 / max(yrs, 0.1)) - 1
        print(f"{base:<6} {activity[base]:>13.1f}% {apy*100:>9.2f}%")

    # Portfolio equal-weight: retorno por settlement = media de los retornos
    rets = pd.concat(
        {b: t["equity"].pct_change() for b, t in tracks.items()}, axis=1
    ).fillna(0.0)
    port = (1 + rets.mean(axis=1)).cumprod()
    print(f"\n{'AÑO':<6} {'APY neto':>9}")
    yearly = []
    for year, g in port.groupby(port.index.year):
        if len(g) < 90:
            continue
        fy = (g.index[-1] - g.index[0]).days / 365
        apy = (g.iloc[-1] / g.iloc[0]) ** (1 / max(fy, 0.1)) - 1
        yearly.append(apy)
        print(f"{year:<6} {apy*100:>8.2f}%")
    if yearly:
        med = float(np.median(yearly))
        n_active3 = sum(1 for v in activity.values() if v >= 30)
        print(f"\nAPY mediano: {med*100:.2f}% | peor año: {min(yearly)*100:.2f}%")
        print(f"Pares con oportunidad >=30% del tiempo: {n_active3} (criterio: >=3)")
        print("Criterio pre-registrado: mediana >=12%, sin años negativos, >=3 pares activos")
        ok = med >= 0.12 and min(yearly) >= 0 and n_active3 >= 3
        print(f"VEREDICTO PRELIMINAR: {'PASA' if ok else 'MUERTO'}")


if __name__ == "__main__":
    main()
