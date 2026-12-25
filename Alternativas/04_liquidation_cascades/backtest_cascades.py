"""
ALT-04 — Backtest de reversión post-cascada de liquidaciones.

Detector (proxy en velas 1h, pre-registrado en REGISTRO.md):
  caída acumulada >= X% en N horas  +  volumen de la ventana >= K veces la
  mediana móvil de 7 días (solo pasado, sin look-ahead).
Entrada LONG al cierre de la vela que completa la condición; salidas por
SL/TP/max_hold del grid pre-fijado.

REUTILIZA el motor real del proyecto (src/backtest/engine._simulate_trades):
misma semántica de SL siempre-activo y mismos fees (0.14% RT) que validó la
auditoría del 10/06. Acá solo se generan las señales.

Uso:
  .venv/Scripts/python.exe -m Alternativas.04_liquidation_cascades.backtest_cascades
  ... --date-from 2020-01-01 --date-to 2022-12-31   (splits)

Salida: CSV con una fila por config en esta carpeta + top por PF en stdout.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# La carpeta arranca con digito (no importable con -m): agregar la raiz del
# proyecto al path para reutilizar src/ sin copiar codigo.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd

from src.config import load_config
from src import db
from src import pairs as pair_registry
from src.backtest.engine import BacktestConfig, _simulate_trades, preprocess_candles

# Grid PRE-REGISTRADO (REGISTRO.md) — no se expande tras ver resultados.
GRID_DROP_PCT = [4.0, 6.0, 8.0, 10.0]
GRID_WINDOW_H = [1, 2, 3]
GRID_VOL_K = [3.0, 5.0, 8.0]
GRID_SL = [1.5, 2.0, 3.0]
GRID_TP = [2.0, 4.0, 6.0]
GRID_HOLD = [6.0, 12.0, 24.0]

VOL_MEDIAN_HOURS = 168  # 7 dias


async def _load_candles(date_from: str | None, date_to: str | None) -> pd.DataFrame:
    q = ("SELECT symbol, timestamp, close, volume FROM candles "
         "WHERE timeframe = '1h' AND symbol = ANY(%s)")
    params: list = [pair_registry.approved()]
    if date_from:
        q += " AND timestamp >= %s"
        params.append(date_from)
    if date_to:
        q += " AND timestamp < %s"
        params.append(date_to)
    q += " ORDER BY symbol, timestamp"
    rows = await db.fetch_all(q, tuple(params))
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df


def detect_cascades(candles: pd.DataFrame, drop_pct: float, window_h: int,
                    vol_k: float) -> list[dict]:
    """Señales LONG en la vela que completa la cascada. Sin look-ahead:
    la mediana de volumen termina ANTES de la ventana de la cascada."""
    signals = []
    for symbol, g in candles.groupby("symbol"):
        g = g.sort_values("timestamp").reset_index(drop=True)
        close = g["close"].values
        vol = g["volume"].values
        n = len(g)
        if n < VOL_MEDIAN_HOURS + window_h + 1:
            continue
        ret = np.full(n, np.nan)
        ret[window_h:] = close[window_h:] / close[:-window_h] - 1.0
        vol_win = pd.Series(vol).rolling(window_h).mean().values
        vol_med = (pd.Series(vol).rolling(VOL_MEDIAN_HOURS).median()
                   .shift(window_h).values)
        hit = (ret <= -drop_pct / 100.0) & (vol_win >= vol_k * vol_med)
        idx = np.flatnonzero(hit & ~np.isnan(vol_med))
        # Debounce: una señal por cascada — saltear hits pegados (< window_h+1h)
        last = -10**9
        ts = g["timestamp"].values
        for i in idx:
            if i - last <= window_h:
                last = i
                continue
            last = i
            signals.append({
                "symbol": symbol,
                "timestamp": pd.Timestamp(ts[i]),
                "direction": "LONG",
                "strength": float(-ret[i] * 100),
                "cumulative_funding": 0.0,
                "percentile_threshold": 0.0,
            })
    return signals


def _monthly_metrics(trades: list[dict]) -> tuple[float, float, int]:
    """(pf_global, consistency_mensual, n_trades) — pnl neto de fees."""
    if not trades:
        return 0.0, 0.0, 0
    df = pd.DataFrame(trades)
    df = df[df["exit_reason"] != "end_of_data"]
    if df.empty:
        return 0.0, 0.0, 0
    net = df["pnl_usd"] - df["fees_usd"]
    gw, gl = net[net > 0].sum(), -net[net < 0].sum()
    pf = min(gw / gl, 10.0) if gl > 0 else 10.0
    df["month"] = pd.to_datetime(df["exit_time"], utc=True).dt.to_period("M")
    cons_n = 0
    months = 0
    for _, mg in df.groupby("month"):
        mnet = mg["pnl_usd"] - mg["fees_usd"]
        months += 1
        if mnet.sum() > 0:
            cons_n += 1
    return float(pf), (cons_n / months * 100 if months else 0.0), len(df)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date-from", default=None)
    ap.add_argument("--date-to", default=None)
    args = ap.parse_args()

    cfg = load_config()
    await db.init_pool(cfg)
    try:
        candles = await _load_candles(args.date_from, args.date_to)
    finally:
        await db.close_pool()
    print(f"Candles: {len(candles):,} | pares: {candles['symbol'].nunique()} | "
          f"{candles['timestamp'].min().date()} -> {candles['timestamp'].max().date()}",
          flush=True)

    # El engine necesita OHLC completo: close como proxy de open/high/low no
    # sirve para SL/TP intra-vela -> recargar con high/low desde el mismo df
    # NO: la query trajo solo close/volume para deteccion. El engine usa
    # (timestamps, highs, lows, closes). Cargamos OHLC aparte una sola vez.
    async def _load_ohlc():
        await db.init_pool(cfg)
        try:
            q = ("SELECT symbol, timestamp, open, high, low, close, volume "
                 "FROM candles WHERE timeframe = '1h' AND symbol = ANY(%s)")
            params: list = [pair_registry.approved()]
            if args.date_from:
                q += " AND timestamp >= %s"; params.append(args.date_from)
            if args.date_to:
                q += " AND timestamp < %s"; params.append(args.date_to)
            q += " ORDER BY symbol, timestamp"
            rows = await db.fetch_all(q, tuple(params))
        finally:
            await db.close_pool()
        df = pd.DataFrame(rows)
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        return df

    ohlc = await _load_ohlc()
    candle_arrays = preprocess_candles(ohlc)
    del ohlc

    results = []
    t0 = time.time()
    det_combos = list(itertools.product(GRID_DROP_PCT, GRID_WINDOW_H, GRID_VOL_K))
    exit_combos = list(itertools.product(GRID_SL, GRID_TP, GRID_HOLD))
    for di, (drop, win, volk) in enumerate(det_combos, 1):
        signals = detect_cascades(candles, drop, win, volk)
        for sl, tp, hold in exit_combos:
            bc = BacktestConfig(stop_loss_pct=sl, take_profit_pct=tp,
                                max_hold_hours=hold, min_hold_hours=0.0,
                                max_open_positions=3)
            trades = _simulate_trades(signals, candle_arrays, bc)
            pf, cons, ntr = _monthly_metrics(trades)
            results.append({
                "drop_pct": drop, "window_h": win, "vol_k": volk,
                "stop_loss_pct": sl, "take_profit_pct": tp, "max_hold_hours": hold,
                "pf": pf, "consistency": cons, "total_trades": ntr,
                "n_signals": len(signals),
            })
        print(f"  detector {di}/{len(det_combos)} (drop {drop}% / {win}h / vol x{volk}): "
              f"{len(signals):,} señales | {time.time()-t0:.0f}s", flush=True)

    df = pd.DataFrame(results)
    tag = ""
    if args.date_from or args.date_to:
        tag = f"_{(args.date_from or 'start')[:10]}_{(args.date_to or 'end')[:10]}".replace("-", "")
    out = Path(__file__).parent / f"cascades_results{tag}.csv"
    df.to_csv(out, index=False)
    print(f"\nGuardado: {out} ({len(df)} configs)", flush=True)

    ok = df[(df["pf"] >= 1.3) & (df["consistency"] >= 60) & (df["total_trades"] >= 400)]
    print(f"Configs que cumplen el triple piso pre-registrado: {len(ok)}")
    print("\nTop 10 por PF (>=100 trades):")
    print(df[df["total_trades"] >= 100].sort_values("pf", ascending=False)
          .head(10).to_string(index=False))


if __name__ == "__main__":
    asyncio.run(main())
