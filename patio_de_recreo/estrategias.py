"""
PATIO DE RECREO — catalogo de mecanicas. Cada funcion devuelve PESOS OBJETIVO
(filas = fechas, columnas = pares). Fila t = objetivo calculado con datos <= t;
el motor la aplica al retorno de t+1.

Convencion: exposicion bruta normalizada a 1 (sin apalancamiento). El vol
targeting del motor la escala hacia ABAJO cuando el mercado se pone violento.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _norm(raw: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    raw = raw.where(close.notna(), 0.0).fillna(0.0)
    g = raw.abs().sum(axis=1)
    return raw.div(g.replace(0.0, np.nan), axis=0).fillna(0.0)


# ------------------------------------------------------------ benchmarks ----
def hold(close: pd.DataFrame) -> pd.DataFrame:
    return _norm(pd.DataFrame(1.0, index=close.index, columns=close.columns), close)


# ------------------------------------------------------ trend following -----
def trend(close: pd.DataFrame, lb: int = 100, largo_solo: bool = True) -> pd.DataFrame:
    """Precio sobre su media movil de `lb` dias -> long; abajo -> short/afuera."""
    ma = close.rolling(lb).mean()
    sig = (close > ma).astype(float)
    if not largo_solo:
        sig = sig - (close <= ma).astype(float) * (close.notna())
    return _norm(sig, close)


def trend_multi(close: pd.DataFrame, lbs=(20, 50, 100, 200), largo_solo=True) -> pd.DataFrame:
    """Ensemble de horizontes: lo que hacen los CTA de verdad (no un solo lookback)."""
    acc = sum((close > close.rolling(l).mean()).astype(float) for l in lbs) / len(lbs)
    if not largo_solo:
        acc = 2 * acc - 1.0
    return _norm(acc.where(close.notna()), close)


def breakout(close: pd.DataFrame, lb: int = 50) -> pd.DataFrame:
    """Donchian: long si el cierre es el maximo de los ultimos lb dias."""
    hi = close.rolling(lb).max()
    return _norm((close >= hi * 0.999).astype(float), close)


# ------------------------------------------------- momentum transversal -----
def momentum_xs(close: pd.DataFrame, lb: int = 30, k: int = 5,
                largo_solo: bool = False) -> pd.DataFrame:
    mom = close.pct_change(lb).where(close.notna())
    rk = mom.rank(axis=1, ascending=False, na_option="keep")
    nv = mom.notna().sum(axis=1)
    raw = rk.le(k).astype(float)
    if not largo_solo:
        raw = raw - rk.gt(nv.values[:, None] - k).astype(float) * mom.notna()
    return _norm(raw, close)


def reversal_xs(close: pd.DataFrame, lb: int = 3, k: int = 5,
                largo_solo: bool = False) -> pd.DataFrame:
    """Lo contrario del momentum: comprar los que MAS cayeron (short-term reversal)."""
    mom = close.pct_change(lb).where(close.notna())
    rk = mom.rank(axis=1, ascending=True, na_option="keep")   # peor = rank 1
    nv = mom.notna().sum(axis=1)
    raw = rk.le(k).astype(float)
    if not largo_solo:
        raw = raw - rk.gt(nv.values[:, None] - k).astype(float) * mom.notna()
    return _norm(raw, close)


# ------------------------------------------------------------- funding -----
def funding_xs(close: pd.DataFrame, funding: pd.DataFrame, lb: int = 30,
               k: int = 5, signo: int = -1) -> pd.DataFrame:
    """Long-short por funding acumulado. signo=-1: long los de funding MAS
    NEGATIVO (te pagan por estar long) y short los de funding mas positivo."""
    f = funding.reindex(index=close.index, columns=close.columns).rolling(lb).sum()
    f = f.where(close.notna())
    rk = f.rank(axis=1, ascending=(signo < 0), na_option="keep")
    nv = f.notna().sum(axis=1)
    raw = rk.le(k).astype(float) - rk.gt(nv.values[:, None] - k).astype(float) * f.notna()
    return _norm(raw, close)


def trend_mas_funding(close: pd.DataFrame, funding: pd.DataFrame, lb: int = 100,
                      f_lb: int = 30) -> pd.DataFrame:
    """Trend following pero solo donde el funding NO esta en tu contra."""
    ma = close.rolling(lb).mean()
    f = funding.reindex(index=close.index, columns=close.columns).rolling(f_lb).sum()
    return _norm(((close > ma) & (f < f.quantile(0.75, axis=1).values[:, None])).astype(float), close)


# --------------------------------------------------------------- pairs -----
def pair_spread(close: pd.DataFrame, a: str, b: str, lb: int = 30,
                z_in: float = 1.5) -> pd.DataFrame:
    """Mean reversion del spread A/B (delta-neutral entre dos activos)."""
    ratio = np.log(close[a] / close[b])
    z = (ratio - ratio.rolling(lb).mean()) / ratio.rolling(lb).std()
    w = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    w[a] = np.where(z < -z_in, 0.5, np.where(z > z_in, -0.5, 0.0))
    w[b] = -w[a]
    return _norm(w, close)


CATALOGO = {
    "hold": hold, "trend": trend, "trend_multi": trend_multi, "breakout": breakout,
    "momentum_xs": momentum_xs, "reversal_xs": reversal_xs,
    "funding_xs": funding_xs, "trend_mas_funding": trend_mas_funding,
    "pair_spread": pair_spread,
}
