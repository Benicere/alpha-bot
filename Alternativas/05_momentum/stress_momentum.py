"""
ALT-05 — Stress tests y barrido de capitales (criterios 3, 4, 5 y 6 del
REGISTRO.md). Se corre DESPUES del screening y NO renegocia ningun criterio.

  3) Walk-forward sin look-ahead: 180d train / 90d test, paso 90. La config se
     elige SOLO con datos hasta train_end y se mide en el test siguiente.
  4) Sensibilidad a costos: x1, x2, x3.
  5) Bootstrap por bloques: anios sinteticos muestreando bloques contiguos de
     retornos diarios (preserva rachas y clustering), distribucion de MaxDD.
  6) Capacidad: $1k / $10k / $100k / $1M con el modelo de impacto pre-registrado.

Uso:
  .venv/Scripts/python.exe Alternativas/05_momentum/stress_momentum.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from backtest_momentum import (curve_for, load_daily, metrics, run_grid)

HERE = Path(__file__).resolve().parent
BLOCK_DAYS = 30
N_BOOTSTRAP = 5000
SEED = 42


def _curve(close, row, cost_mult=1.0, capital=None, usd_vol=None):
    return curve_for(close, row, cost_mult, capital, usd_vol)


# ------------------------------------------------- 3) walk-forward ----------
def walk_forward(close, train_d=180, test_d=90, step_d=90) -> pd.DataFrame:
    out = []
    n = len(close)
    start = 0
    while start + train_d + test_d <= n:
        tr = close.iloc[start:start + train_d]
        te = close.iloc[start + train_d - 31:start + train_d + test_d]  # +31 para el lookback
        # elegir la mejor config SOLO con el train
        g = run_grid(tr)
        g = g[g["cagr"].notna()]
        if g.empty:
            start += step_d
            continue
        best = g.sort_values("sharpe", ascending=False).iloc[0]
        curve = _curve(te, best)
        m = metrics(curve.iloc[31:])   # descartar el warm-up del lookback
        out.append({"train_end": tr.index[-1].date(), "test_end": te.index[-1].date(),
                    "strategy": best["strategy"], "lookback_d": best["lookback_d"],
                    "rebalance_d": best["rebalance_d"], "direction": best["direction"],
                    "sizing": best["sizing"], "k": best["k"],
                    "test_return": m["final"] - 1 if m["final"] == m["final"] else np.nan,
                    "test_max_dd": m["max_dd"]})
        start += step_d
    return pd.DataFrame(out)


# ------------------------------------------------- 5) bootstrap -------------
def bootstrap_blocks(curve: pd.Series, n_runs=N_BOOTSTRAP, horizon_d=365,
                     block_d=BLOCK_DAYS, seed=SEED) -> dict:
    r = curve.pct_change().dropna().values
    if len(r) < block_d * 2:
        return {}
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(horizon_d / block_d))
    starts = rng.integers(0, len(r) - block_d, size=(n_runs, n_blocks))
    dds, finals = np.empty(n_runs), np.empty(n_runs)
    for i in range(n_runs):
        path = np.concatenate([r[s:s + block_d] for s in starts[i]])[:horizon_d]
        eq = np.cumprod(1 + path)
        peak = np.maximum.accumulate(eq)
        dds[i] = ((eq - peak) / peak).min()
        finals[i] = eq[-1] - 1
    return {"maxdd_p50": np.percentile(dds, 50), "maxdd_p90": np.percentile(dds, 10),
            "maxdd_peor": dds.min(), "ret_p5": np.percentile(finals, 5),
            "ret_p50": np.percentile(finals, 50), "ret_p95": np.percentile(finals, 95),
            "p_perdida": float((finals < 0).mean()),
            "p_ruina_50": float((dds <= -0.5).mean())}


def main():
    close, usd_vol = load_daily()
    full = pd.read_csv(HERE / "momentum_results.csv")

    # configs a stressear: la mejor por CAGR, por Sharpe y por MaxDD
    picks = {
        "mejor_CAGR": full.sort_values("cagr", ascending=False).iloc[0],
        "mejor_Sharpe": full.sort_values("sharpe", ascending=False).iloc[0],
        "mejor_MaxDD": full.sort_values("max_dd", ascending=False).iloc[0],
    }
    print("=" * 78)
    print("CONFIGS BAJO STRESS")
    print("=" * 78)
    for name, row in picks.items():
        print(f"  {name:12} {row['strategy']:12} lb={row['lookback_d']:>2}d "
              f"reb={row['rebalance_d']}d {row['direction']:10} {row['sizing']:7} "
              f"k={row['k']} | CAGR {row['cagr']:>7.1%} Sharpe {row['sharpe']:.2f} "
              f"MaxDD {row['max_dd']:>7.1%}")

    # ---------------- 4) costos
    print("\n" + "=" * 78)
    print("CRITERIO 4 — SENSIBILIDAD A COSTOS")
    print("=" * 78)
    rows = []
    for name, row in picks.items():
        base = None
        for mult in (1.0, 2.0, 3.0):
            m = metrics(_curve(close, row, cost_mult=mult))
            if mult == 1.0:
                base = m["cagr"]
            rows.append({"config": name, "cost_mult": mult, "cagr": m["cagr"],
                         "sharpe": m["sharpe"], "max_dd": m["max_dd"],
                         "pct_del_base": m["cagr"] / base if base else np.nan})
    costos = pd.DataFrame(rows)
    print(costos.to_string(index=False, formatters={
        "cagr": "{:.1%}".format, "sharpe": "{:.2f}".format,
        "max_dd": "{:.1%}".format, "pct_del_base": "{:.0%}".format}))
    costos.to_csv(HERE / "stress_costos.csv", index=False)

    # ---------------- 3) walk-forward
    print("\n" + "=" * 78)
    print("CRITERIO 3 — WALK-FORWARD (180d train / 90d test, sin look-ahead)")
    print("=" * 78)
    wf = walk_forward(close)
    wf.to_csv(HERE / "stress_walkforward.csv", index=False)
    pos = (wf["test_return"] > 0).mean()
    print(f"  ventanas out-of-sample: {len(wf)}")
    print(f"  ventanas positivas: {(wf['test_return'] > 0).sum()}/{len(wf)} = {pos:.0%} "
          f"(criterio: >= 60%)")
    print(f"  retorno OOS mediano: {wf['test_return'].median():.1%}")
    print(f"  retorno OOS medio:   {wf['test_return'].mean():.1%}")
    print(f"  peor ventana: {wf['test_return'].min():.1%} | mejor: {wf['test_return'].max():.1%}")
    print(f"  MaxDD OOS mediano: {wf['test_max_dd'].median():.1%}")
    print("\n  configs elegidas por el train (cuantas veces cada una):")
    print(wf.groupby(["strategy", "lookback_d", "direction"]).size()
            .sort_values(ascending=False).head(6).to_string())

    # ---------------- 5) bootstrap
    print("\n" + "=" * 78)
    print("CRITERIO 5 — BOOTSTRAP POR BLOQUES (5.000 anios sinteticos)")
    print("=" * 78)
    rows = []
    for name, row in picks.items():
        st = bootstrap_blocks(_curve(close, row))
        rows.append({"config": name, **st})
    boot = pd.DataFrame(rows)
    boot.to_csv(HERE / "stress_bootstrap.csv", index=False)
    print(boot.to_string(index=False, formatters={
        c: "{:.1%}".format for c in boot.columns if c != "config"}))

    # ---------------- 6) capacidad
    print("\n" + "=" * 78)
    print("CRITERIO 6 — CAPACIDAD (impacto de mercado por capital)")
    print("=" * 78)
    rows = []
    for name, row in picks.items():
        for cap in (1_000, 10_000, 100_000, 1_000_000):
            m = metrics(_curve(close, row, capital=cap, usd_vol=usd_vol))
            rows.append({"config": name, "capital": cap, "cagr": m["cagr"],
                         "sharpe": m["sharpe"], "max_dd": m["max_dd"]})
    cap_df = pd.DataFrame(rows)
    ref = cap_df[cap_df["capital"] == 10_000].set_index("config")["cagr"]
    cap_df["vs_10k"] = cap_df.apply(lambda r: r["cagr"] / ref[r["config"]], axis=1)
    cap_df.to_csv(HERE / "stress_capacidad.csv", index=False)
    print(cap_df.to_string(index=False, formatters={
        "cagr": "{:.1%}".format, "sharpe": "{:.2f}".format,
        "max_dd": "{:.1%}".format, "vs_10k": "{:.0%}".format,
        "capital": "${:,.0f}".format}))

    print("\nCSVs escritos en", HERE)


if __name__ == "__main__":
    main()
