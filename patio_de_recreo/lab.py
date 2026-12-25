"""
PATIO DE RECREO — motor comun para explorar mecanicas sin restricciones.

Hereda lo validado de ALT-05 (18 tests: no look-ahead, costos vs turnover,
drift de pesos) y le agrega lo que faltaba para explorar en serio:

  - VOL TARGETING: escalar la exposicion para apuntar a una volatilidad
    objetivo. Sin apalancamiento (cap 1.0): cuando el mercado se pone violento
    se achica la posicion, cuando se calma se vuelve al 100%. Es lo que hace la
    diferencia entre un backtest lindo y algo operable.
  - UNIVERSOS: 'limpio' (BTC+ETH, cero sesgo de supervivencia porque no se van
    a delistar nunca) vs 'amplio' (36 pares, con el asterisco).
  - Metricas mensuales, que es lo que se pregunta de verdad.

REGLA DE LA CASA: ninguna estrategia se reporta como viva sin pasar por
`evaluar()`, que aplica el mismo cuestionario a todas.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg
import yaml
from dotenv import load_dotenv
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.backtest.engine import SLIPPAGE, TAKER_FEE

COST_PER_SIDE = TAKER_FEE + SLIPPAGE      # 0.07% por lado
TRADING_DAYS = 365
LIMPIO = ["BTC/USDT:USDT", "ETH/USDT:USDT"]


# =========================================================== datos ==========
_cache: dict = {}


def _dsn() -> str:
    load_dotenv(ROOT / ".env")
    return (f"host=localhost port=5432 dbname=alpha_bot user=postgres "
            f"password={os.environ['POSTGRES_PASSWORD']}")


def datos(freq: str = "1D") -> dict:
    """Panel de precios/volumen/funding. Cachea por frecuencia."""
    if freq in _cache:
        return _cache[freq]

    approved = yaml.safe_load((ROOT / "config/pairs.yaml").read_text(encoding="utf-8"))["approved"]
    with psycopg.connect(_dsn(), row_factory=dict_row) as conn:
        c = pd.DataFrame(conn.execute(
            "SELECT symbol, timestamp, open, high, low, close, volume FROM candles "
            "WHERE timeframe='1h' AND symbol = ANY(%s) ORDER BY timestamp", (approved,)).fetchall())
        f = pd.DataFrame(conn.execute(
            "SELECT symbol, timestamp, rate FROM funding_rates "
            "WHERE symbol = ANY(%s) ORDER BY timestamp", (approved,)).fetchall())

    for col in ("open", "high", "low", "close", "volume"):
        c[col] = c[col].astype(float)
    c["timestamp"] = pd.to_datetime(c["timestamp"], utc=True)
    c["usd"] = c["volume"] * c["close"]
    f["timestamp"] = pd.to_datetime(f["timestamp"], utc=True)
    f["rate"] = f["rate"].astype(float)

    px_h = c.pivot_table(index="timestamp", columns="symbol", values="close")
    out = {
        "close_h": px_h,
        "close": px_h.resample(freq).last(),
        "high": c.pivot_table(index="timestamp", columns="symbol", values="high").resample(freq).max(),
        "low": c.pivot_table(index="timestamp", columns="symbol", values="low").resample(freq).min(),
        "usd_vol": c.pivot_table(index="timestamp", columns="symbol", values="usd",
                                 aggfunc="sum").resample(freq).sum(),
        "funding": f.pivot_table(index="timestamp", columns="symbol",
                                 values="rate").resample(freq).sum(),
    }
    _cache[freq] = out
    return out


# =========================================================== motor ==========
def simular(close: pd.DataFrame, target_w: pd.DataFrame, rebalance: int = 1,
            cost_mult: float = 1.0, vol_target: float | None = None,
            vol_window: int = 30, max_leverage: float = 1.0,
            capital: float | None = None, usd_vol: pd.DataFrame | None = None,
            impact_k: float = 0.1) -> tuple[pd.Series, dict]:
    """Simula un portafolio. Devuelve (equity, stats).

    Cableado temporal (validado en ALT-05): los pesos fijados en la barra t se
    aplican al retorno de t+1. El primer rebalanceo cae siempre en la barra 1.
    """
    rets = close.pct_change().fillna(0.0)
    dates, symbols = close.index, close.columns
    n = len(dates)

    # --- vol targeting: escala calculada SOLO con pasado -------------------
    scale = np.ones(n)
    if vol_target:
        port_ret_proxy = (target_w.shift(1) * rets).sum(axis=1)
        realized = port_ret_proxy.rolling(vol_window).std() * np.sqrt(TRADING_DAYS)
        s = (vol_target / realized.replace(0.0, np.nan)).clip(upper=max_leverage)
        scale = s.shift(1).fillna(0.0).values      # shift: no usar la vol de hoy

    equity = np.ones(n)
    w = np.zeros(len(symbols))
    turnover_total, n_rebal = 0.0, 0
    cost_rate = COST_PER_SIDE * cost_mult
    tw, rt = target_w.values, rets.values
    vol_arr = usd_vol.reindex(columns=symbols).values if usd_vol is not None else None
    expo = np.zeros(n)

    for i in range(1, n):
        r = rt[i]
        growth = 1.0 + float(np.dot(w, r))
        if growth <= 0:
            equity[i:] = 0.0
            break
        w = w * (1.0 + r) / growth
        equity[i] = equity[i - 1] * growth
        expo[i] = np.abs(w).sum()

        if (i - 1) % rebalance == 0:
            target = tw[i] * scale[i]
            turnover = float(np.abs(target - w).sum())
            cost = turnover * cost_rate

            if vol_arr is not None and capital:
                notional = np.abs(target - w) * capital * equity[i]
                hourly = np.nan_to_num(vol_arr[i], nan=0.0) / 24.0
                with np.errstate(divide="ignore", invalid="ignore"):
                    frac = np.where(hourly > 0, notional / hourly, 0.0)
                impact = float((impact_k * frac * notional).sum())
                denom = capital * equity[i]
                cost += impact / denom if denom > 0 else 0.0

            equity[i] *= max(0.0, 1.0 - cost)
            turnover_total += turnover
            n_rebal += 1
            w = target.copy()

    return pd.Series(equity, index=dates), {
        "turnover": turnover_total, "n_rebal": n_rebal,
        "expo_media": float(np.mean(expo[expo > 0])) if (expo > 0).any() else 0.0}


# ========================================================= metricas =========
def metricas(curve: pd.Series) -> dict:
    curve = curve.dropna()
    vacio = {k: np.nan for k in ("cagr", "mensual", "sharpe", "sortino", "max_dd",
                                 "calmar", "vol", "final", "meses_pos", "peor_mes")}
    if len(curve) < 30 or curve.iloc[0] <= 0 or curve.iloc[-1] <= 0:
        return vacio

    years = (curve.index[-1] - curve.index[0]).days / 365.25
    final = float(curve.iloc[-1] / curve.iloc[0])
    if years <= 0 or final <= 0:
        return vacio
    cagr = final ** (1 / years) - 1

    d = curve.pct_change().dropna()
    vol = float(d.std() * np.sqrt(TRADING_DAYS))
    sharpe = float(d.mean() / d.std() * np.sqrt(TRADING_DAYS)) if d.std() > 0 else np.nan
    down = d[d < 0].std()
    sortino = float(d.mean() / down * np.sqrt(TRADING_DAYS)) if down and down > 0 else np.nan

    peak = curve.cummax()
    max_dd = float(((curve - peak) / peak).min())
    m = curve.resample("ME").last().pct_change().dropna()

    return {"cagr": cagr, "mensual": (1 + cagr) ** (1 / 12) - 1, "sharpe": sharpe,
            "sortino": sortino, "max_dd": max_dd,
            "calmar": cagr / abs(max_dd) if max_dd else np.nan, "vol": vol,
            "final": final, "meses_pos": float((m > 0).mean()) if len(m) else np.nan,
            "peor_mes": float(m.min()) if len(m) else np.nan}


def bootstrap(curve: pd.Series, n_runs=3000, horizon=365, block=30, seed=42) -> dict:
    """Anios sinteticos por bloques contiguos (preserva rachas)."""
    r = curve.pct_change().dropna().values
    if len(r) < block * 3:
        return {}
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(horizon / block))
    starts = rng.integers(0, len(r) - block, size=(n_runs, nb))
    dd = np.empty(n_runs); fin = np.empty(n_runs)
    for i in range(n_runs):
        p = np.concatenate([r[s:s + block] for s in starts[i]])[:horizon]
        eq = np.cumprod(1 + p)
        pk = np.maximum.accumulate(eq)
        dd[i] = ((eq - pk) / pk).min(); fin[i] = eq[-1] - 1
    return {"dd_p90": float(np.percentile(dd, 10)), "ret_p5": float(np.percentile(fin, 5)),
            "ret_p50": float(np.percentile(fin, 50)),
            "p_year_neg": float((fin < 0).mean()), "p_ruina50": float((dd <= -0.5).mean())}


def evaluar(nombre: str, close: pd.DataFrame, target_w: pd.DataFrame, **kw) -> dict:
    """El mismo cuestionario para todas: base, splits, costos x3, bootstrap."""
    base, st = simular(close, target_w, **kw)
    m = metricas(base)

    corte = "2023-01-01"
    a = close[close.index < corte]; b = close[close.index >= corte]
    m_a = metricas(simular(a, target_w.reindex(a.index), **kw)[0]) if len(a) > 60 else {}
    m_b = metricas(simular(b, target_w.reindex(b.index), **kw)[0]) if len(b) > 60 else {}

    kw3 = {**kw, "cost_mult": kw.get("cost_mult", 1.0) * 3}
    m_x3 = metricas(simular(close, target_w, **kw3)[0])
    bs = bootstrap(base)

    return {"estrategia": nombre, **m, "expo_media": st["expo_media"],
            "cagr_2020_22": m_a.get("cagr", np.nan), "cagr_2023_26": m_b.get("cagr", np.nan),
            "cagr_costo_x3": m_x3.get("cagr", np.nan), **bs, "_curve": base}
