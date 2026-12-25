"""
ALT-05 — Backtest de momentum / trend following (pre-registrado en REGISTRO.md).

DOS ESTRATEGIAS (grid firmado antes de correr, NO se expande):

  A) TIME-SERIES momentum: cada par contra si mismo. Si su retorno de los
     ultimos L dias es positivo -> LONG; negativo -> SHORT (o afuera).
  B) CROSS-SECTIONAL momentum: rankear todos los pares por retorno de L dias,
     LONG los k mejores, SHORT los k peores (o solo los k mejores).

MOTOR PROPIO, no `_simulate_trades`. Razon honesta: el motor del proyecto es de
trades discretos con SL/TP fijos y el trend following NO tiene take profit (su
salida es la reversion de la senal). Forzarlo al motor viejo mediria otra
estrategia. Se reutilizan las constantes de fees reales del engine, la carga de
datos y el universo `approved`.

SIN LOOK-AHEAD: la senal del dia t usa solo cierres hasta t, y se aplica al
retorno t -> t+1 (los pesos van shifteados una barra).

RESOLUCION DIARIA: el pre-registro habla en horas; se resamplea a cierre diario
(24h=1d, 72h=3d, 168h=7d, 336h=14d, 720h=30d). Para estrategias con holds de
dias o semanas, el MaxDD diario vs horario difiere poco, y baja el costo de
computo de 55.000 barras a 2.300.

Uso:
  .venv/Scripts/python.exe Alternativas/05_momentum/backtest_momentum.py
  ... --date-from 2020-01-01 --date-to 2022-12-31    (split A)
  ... --cost-mult 3                                   (stress de costos)
  ... --capital 100000                                (impacto de mercado)

Salida: CSV con una fila por config + resumen en stdout.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from itertools import product
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# La carpeta arranca con digito (no importable con -m): raiz del proyecto al path.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd
import psycopg
import yaml
from dotenv import load_dotenv
from psycopg.rows import dict_row

from src.backtest.engine import SLIPPAGE, TAKER_FEE

ROOT = Path(__file__).resolve().parents[2]
COST_PER_SIDE = TAKER_FEE + SLIPPAGE          # 0.07% por lado, del motor real
TRADING_DAYS = 365                            # cripto opera todos los dias

# --- Grid PRE-REGISTRADO (REGISTRO.md) — no se expande tras ver resultados ---
LOOKBACKS_D = [1, 3, 7, 14, 30]               # 24, 72, 168, 336, 720 horas
REBALANCE_D = [1, 7]                          # 24, 168 horas
DIRECTIONS = ["long_only", "long_short"]
SIZINGS = ["equal", "inv_vol"]                # solo estrategia A
KS = [3, 5, 8]                                # solo estrategia B

VOL_WINDOW_D = 30                             # ventana para inverse-vol
IMPACT_K = 0.1                                # modelo de impacto pre-registrado


# ----------------------------------------------------------------- datos ----
def load_daily() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cierres y volumen en USD, diarios, de los pares aprobados."""
    load_dotenv(ROOT / ".env")
    dsn = (f"host=localhost port=5432 dbname=alpha_bot user=postgres "
           f"password={os.environ['POSTGRES_PASSWORD']}")
    approved = yaml.safe_load((ROOT / "config/pairs.yaml").read_text(encoding="utf-8"))["approved"]

    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        rows = conn.execute(
            "SELECT symbol, timestamp, close, volume FROM candles "
            "WHERE timeframe = '1h' AND symbol = ANY(%s) ORDER BY timestamp",
            (approved,),
        ).fetchall()

    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["close"] = df["close"].astype(float)
    df["volume"] = df["volume"].astype(float)
    df["usd_vol"] = df["volume"] * df["close"]

    close = df.pivot_table(index="timestamp", columns="symbol", values="close").resample("1D").last()
    # volumen: suma del dia (no promedio) -> USD operados por dia
    usd_vol = df.pivot_table(index="timestamp", columns="symbol", values="usd_vol",
                             aggfunc="sum").resample("1D").sum()
    return close, usd_vol


# --------------------------------------------------------------- señales ----
def weights_timeseries(close: pd.DataFrame, lookback: int, direction: str,
                       sizing: str) -> pd.DataFrame:
    """Pesos objetivo de time-series momentum. Fila t = objetivo con datos <= t."""
    mom = close.pct_change(lookback)
    if direction == "long_only":
        raw = (mom > 0).astype(float)
    else:
        raw = np.sign(mom).fillna(0.0)

    if sizing == "inv_vol":
        vol = close.pct_change().rolling(VOL_WINDOW_D).std()
        raw = raw / vol.replace(0.0, np.nan)

    raw = raw.where(close.notna(), 0.0).fillna(0.0)
    gross = raw.abs().sum(axis=1)
    return raw.div(gross.replace(0.0, np.nan), axis=0).fillna(0.0)


def weights_crosssec(close: pd.DataFrame, lookback: int, k: int,
                     direction: str) -> pd.DataFrame:
    """Pesos objetivo de cross-sectional momentum (top-k / bottom-k)."""
    mom = close.pct_change(lookback)
    mom = mom.where(close.notna())
    ranks = mom.rank(axis=1, ascending=False, na_option="keep")
    n_valid = mom.notna().sum(axis=1)

    longs = ranks.le(k) & n_valid.ge(2 * k if direction == "long_short" else k).values[:, None]
    raw = longs.astype(float)
    if direction == "long_short":
        shorts = ranks.gt(n_valid.values[:, None] - k) & mom.notna()
        raw = raw - shorts.astype(float)

    gross = raw.abs().sum(axis=1)
    return raw.div(gross.replace(0.0, np.nan), axis=0).fillna(0.0)


# ---------------------------------------------------------------- motor -----
def simulate(close: pd.DataFrame, target_w: pd.DataFrame, rebalance_d: int,
             cost_mult: float = 1.0, capital: float | None = None,
             usd_vol: pd.DataFrame | None = None) -> tuple[pd.Series, dict]:
    """Simula el portafolio. Devuelve (curva de equity, stats).

    - Los pesos SOLO cambian en dias de rebalanceo; entre medio derivan con los
      precios (que es lo que pasa de verdad si no tocas nada).
    - El costo se cobra sobre el turnover efectivo de cada rebalanceo.
    - Si `capital` y `usd_vol` vienen, se suma impacto de mercado.
    """
    rets = close.pct_change().fillna(0.0)
    dates = close.index
    n = len(dates)
    symbols = close.columns

    equity = np.ones(n)
    w = np.zeros(len(symbols))          # pesos vigentes (derivan con el precio)
    turnover_total = 0.0
    n_rebal = 0
    cost_rate = COST_PER_SIDE * cost_mult

    tw = target_w.values
    rt = rets.values
    vol_arr = usd_vol.reindex(columns=symbols).values if usd_vol is not None else None

    for i in range(1, n):
        # 1) drift: los pesos de ayer se mueven con el retorno de hoy
        r = rt[i]
        growth = 1.0 + float(np.dot(w, r))
        if growth <= 0:                  # ruina dentro de la barra
            equity[i:] = 0.0
            break
        w = w * (1.0 + r) / growth
        equity[i] = equity[i - 1] * growth

        # 2) rebalanceo (usa la senal de la barra i, se aplica de i+1 en adelante).
        #    (i-1) % rebalance_d: el primer rebalanceo cae SIEMPRE en i=1, sin
        #    importar la frecuencia. Con `i % rebalance_d` una config semanal
        #    arrancaba invertida el dia 7 y una diaria el dia 1 -> no eran
        #    comparables entre si.
        if (i - 1) % rebalance_d == 0:
            target = tw[i]
            turnover = float(np.abs(target - w).sum())
            cost = turnover * cost_rate

            if vol_arr is not None and capital:
                notional = np.abs(target - w) * capital * equity[i]
                hourly_vol = np.nan_to_num(vol_arr[i], nan=0.0) / 24.0
                with np.errstate(divide="ignore", invalid="ignore"):
                    frac = np.where(hourly_vol > 0, notional / hourly_vol, 0.0)
                impact_usd = float((IMPACT_K * frac * notional).sum())
                denom = capital * equity[i]
                cost += impact_usd / denom if denom > 0 else 0.0

            equity[i] *= max(0.0, 1.0 - cost)
            turnover_total += turnover
            n_rebal += 1
            w = target.copy()

    curve = pd.Series(equity, index=dates)
    return curve, {"turnover_total": turnover_total, "n_rebalances": n_rebal}


# -------------------------------------------------------------- metricas ----
def metrics(curve: pd.Series) -> dict:
    curve = curve.dropna()
    if len(curve) < 2 or curve.iloc[0] <= 0:
        return {"cagr": np.nan, "sharpe": np.nan, "max_dd": np.nan,
                "vol": np.nan, "final": np.nan, "pos_years": np.nan, "n_years": 0}

    years = (curve.index[-1] - curve.index[0]).days / 365.25
    final = float(curve.iloc[-1] / curve.iloc[0])
    cagr = final ** (1 / years) - 1 if years > 0 and final > 0 else -1.0

    daily = curve.pct_change().dropna()
    vol = float(daily.std() * np.sqrt(TRADING_DAYS))
    sharpe = float(daily.mean() / daily.std() * np.sqrt(TRADING_DAYS)) if daily.std() > 0 else np.nan

    peak = curve.cummax()
    max_dd = float(((curve - peak) / peak).min())

    yearly = curve.resample("YE").last().pct_change().dropna()
    pos_years = float((yearly > 0).mean()) if len(yearly) else np.nan

    return {"cagr": cagr, "sharpe": sharpe, "max_dd": max_dd, "vol": vol,
            "final": final, "pos_years": pos_years, "n_years": len(yearly)}


# ------------------------------------------------------------- screening ----
def run_grid(close: pd.DataFrame, usd_vol: pd.DataFrame | None = None,
             cost_mult: float = 1.0, capital: float | None = None) -> pd.DataFrame:
    out = []

    for lb, rb, d, sz in product(LOOKBACKS_D, REBALANCE_D, DIRECTIONS, SIZINGS):
        tw = weights_timeseries(close, lb, d, sz)
        curve, st = simulate(close, tw, rb, cost_mult, capital, usd_vol)
        out.append({"strategy": "A_timeseries", "lookback_d": lb, "rebalance_d": rb,
                    "direction": d, "sizing": sz, "k": None,
                    **metrics(curve), **st})

    for lb, rb, d, k in product(LOOKBACKS_D, REBALANCE_D, DIRECTIONS, KS):
        tw = weights_crosssec(close, lb, k, d)
        curve, st = simulate(close, tw, rb, cost_mult, capital, usd_vol)
        out.append({"strategy": "B_crosssec", "lookback_d": lb, "rebalance_d": rb,
                    "direction": d, "sizing": "equal", "k": k,
                    **metrics(curve), **st})

    return pd.DataFrame(out)


def curve_for(close: pd.DataFrame, row, cost_mult: float = 1.0,
              capital: float | None = None,
              usd_vol: pd.DataFrame | None = None) -> pd.Series:
    """Recalcula la curva de una fila del grid (para stress y reportes)."""
    if row["strategy"] == "A_timeseries":
        tw = weights_timeseries(close, int(row["lookback_d"]), row["direction"], row["sizing"])
    else:
        tw = weights_crosssec(close, int(row["lookback_d"]), int(row["k"]), row["direction"])
    curve, _ = simulate(close, tw, int(row["rebalance_d"]), cost_mult, capital, usd_vol)
    return curve


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date-from")
    ap.add_argument("--date-to")
    ap.add_argument("--cost-mult", type=float, default=1.0)
    ap.add_argument("--capital", type=float, default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    close, usd_vol = load_daily()
    if args.date_from:
        close = close[close.index >= args.date_from]
        usd_vol = usd_vol[usd_vol.index >= args.date_from]
    if args.date_to:
        close = close[close.index <= args.date_to]
        usd_vol = usd_vol[usd_vol.index <= args.date_to]

    print(f"Velas diarias: {close.shape[0]} dias x {close.shape[1]} pares "
          f"({close.index[0].date()} -> {close.index[-1].date()})")
    print(f"Costos: {COST_PER_SIDE * args.cost_mult * 100:.3f}% por lado "
          f"(x{args.cost_mult}) | capital: {args.capital or 'sin impacto'}")

    df = run_grid(close, usd_vol if args.capital else None, args.cost_mult, args.capital)

    out = args.out or (Path(__file__).parent / "momentum_results.csv")
    df.to_csv(out, index=False)
    print(f"\n{len(df)} configs -> {out}")

    top = df.sort_values("cagr", ascending=False).head(12)
    cols = ["strategy", "lookback_d", "rebalance_d", "direction", "sizing", "k",
            "cagr", "sharpe", "max_dd", "pos_years"]
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print("\nTOP 12 por CAGR:")
        print(top[cols].to_string(index=False,
              formatters={"cagr": "{:.1%}".format, "sharpe": "{:.2f}".format,
                          "max_dd": "{:.1%}".format, "pos_years": "{:.0%}".format}))


if __name__ == "__main__":
    main()
