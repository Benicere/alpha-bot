"""
Motor local: lo mismo que `afuera/lab.py` con UN cambio — costo POR ACTIVO.

Por qué hacía falta: mezclar ETFs (0,03% por lado) con cripto (0,07%) en el
mismo portafolio y cobrarle a todo el costo del ETF haría ver a la mezcla mejor
de lo que es, y cobrarle a todo el de cripto castigaría a la parte tradicional.
Cualquiera de las dos opciones mide algo distinto de lo que dice medir — el
patrón que ya apareció cinco veces en este proyecto.

`test_paridad_local()` verifica que con un costo uniforme este motor devuelve
EXACTAMENTE la curva de `lab.simular`. Si esa prueba falla, este archivo miente.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from afuera import lab

TRADING_DAYS = 252

# Costo por lado. ETFs: 0,03% (comisión ~0 + medio spread). Cripto: 0,07%, el
# mismo que usa el patio de recreo para BTC/ETH en Binance spot.
COSTO_ETF = 0.0003
COSTO_CRIPTO = 0.0007


def costos_por_activo(cols) -> np.ndarray:
    return np.array([COSTO_CRIPTO if "-USD" in c else COSTO_ETF for c in cols])


def simular(close: pd.DataFrame, target_w: pd.DataFrame, rebalance: int = 1,
            cost_mult: float = 1.0, vol_target: float | None = None,
            vol_window: int = 60, max_leverage: float = 1.0,
            trading_days: int = TRADING_DAYS,
            costos: np.ndarray | float | None = None) -> tuple[pd.Series, dict]:
    """Idéntico a lab.simular salvo que `costos` puede ser un vector por activo."""
    rets = close.pct_change().fillna(0.0)
    dates, symbols = close.index, close.columns
    n = len(dates)

    if costos is None:
        costos = costos_por_activo(symbols)
    cost_vec = (np.full(len(symbols), float(costos))
                if np.isscalar(costos) else np.asarray(costos, dtype=float))
    cost_vec = cost_vec * cost_mult

    scale = np.ones(n)
    if vol_target:
        port_ret_proxy = (target_w.shift(1) * rets).sum(axis=1)
        realized = port_ret_proxy.rolling(vol_window).std() * np.sqrt(trading_days)
        s = (vol_target / realized.replace(0.0, np.nan)).clip(upper=max_leverage)
        scale = s.shift(1).fillna(0.0).values

    equity = np.ones(n)
    w = np.zeros(len(symbols))
    turnover_total, n_rebal = 0.0, 0
    tw, rt = target_w.values, rets.values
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
            delta = np.abs(target - w)
            cost = float(np.dot(delta, cost_vec))       # <- el único cambio
            equity[i] *= max(0.0, 1.0 - cost)
            turnover_total += float(delta.sum())
            n_rebal += 1
            w = target.copy()

    return pd.Series(equity, index=dates), {
        "turnover": turnover_total, "n_rebal": n_rebal,
        "expo_media": float(np.mean(expo[expo > 0])) if (expo > 0).any() else 0.0}


def metricas(curve: pd.Series, trading_days: int = TRADING_DAYS) -> dict:
    """
    Como lab.metricas pero los años se cuentan en RUEDAS/252, no en días de
    calendario. Necesario porque más adelante se empalman series con tramos
    recortados (los bulls excluidos) y ahí el calendario mentiría.
    """
    curve = curve.dropna()
    vacio = {k: np.nan for k in ("cagr", "sharpe", "sortino", "max_dd", "calmar",
                                 "vol", "final", "n_dias", "años")}
    if len(curve) < 60 or curve.iloc[0] <= 0 or curve.iloc[-1] <= 0:
        return vacio
    d = curve.pct_change().dropna()
    return metricas_de_retornos(d, trading_days)


def metricas_de_retornos(d: pd.Series, trading_days: int = TRADING_DAYS) -> dict:
    d = d.dropna()
    if len(d) < 60:
        return {k: np.nan for k in ("cagr", "sharpe", "sortino", "max_dd",
                                    "calmar", "vol", "final", "n_dias", "años")}
    años = len(d) / trading_days
    curve = (1 + d).cumprod()
    final = float(curve.iloc[-1])
    cagr = final ** (1 / años) - 1 if final > 0 else -1.0
    vol = float(d.std() * np.sqrt(trading_days))
    sharpe = float(d.mean() / d.std() * np.sqrt(trading_days)) if d.std() > 0 else np.nan
    down = d[d < 0].std()
    sortino = float(d.mean() / down * np.sqrt(trading_days)) if down and down > 0 else np.nan
    peak = curve.cummax()
    max_dd = float(((curve - peak) / peak).min())
    return {"cagr": cagr, "sharpe": sharpe, "sortino": sortino, "max_dd": max_dd,
            "calmar": cagr / abs(max_dd) if max_dd else np.nan, "vol": vol,
            "final": final, "n_dias": len(d), "años": años}


# ------------------------------------------------------------------ riesgo --
COSTO_FINANCIAR_ANUAL = 0.02      # mismo supuesto que afuera/ronda3.py


def escalar_a_vol(rets: pd.Series, vol_objetivo: float, cap: float = 3.0,
                  rendir_efectivo: bool = False) -> tuple[pd.Series, float]:
    """
    Lleva una serie de retornos al nivel de volatilidad de la vara.

    factor > 1 → hay que pedir prestado, y se paga 2% anual sobre la parte
    prestada. factor < 1 → sobra efectivo. Por defecto ese efectivo NO rinde
    (es el supuesto conservador de ronda3.py y castiga a las estrategias de vol
    alta escaladas hacia abajo, que es justo el caso de cripto). Con
    `rendir_efectivo` se le acredita el mismo 2%, que es el tratamiento
    simétrico. Se reportan las dos.
    """
    vol = float(rets.std() * np.sqrt(TRADING_DAYS))
    if vol <= 0:
        return rets, 1.0
    f = min(vol_objetivo / vol, cap)
    out = rets * f
    if f > 1.0:
        out = out - COSTO_FINANCIAR_ANUAL * (f - 1.0) / TRADING_DAYS
    elif f < 1.0 and rendir_efectivo:
        out = out + COSTO_FINANCIAR_ANUAL * (1.0 - f) / TRADING_DAYS
    return out, f


def test_paridad_local() -> None:
    """Con costo uniforme, este motor y lab.simular tienen que dar lo mismo."""
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2015-01-01", periods=900)
    px = pd.DataFrame(np.cumprod(1 + rng.normal(0.0004, 0.015, (900, 4)), axis=0),
                      index=idx, columns=["A", "B", "C", "D"])
    tw = pd.DataFrame(0.25, index=idx, columns=px.columns)
    tw.iloc[::7] = 0.1
    for vt in (None, 0.10):
        a, _ = lab.simular(px, tw, vol_target=vt, cost_per_side=0.0003)
        b, _ = simular(px, tw, vol_target=vt, costos=0.0003)
        assert np.allclose(a.values, b.values, atol=1e-12), f"PARIDAD ROTA vt={vt}"
    print("  paridad local OK: con costo uniforme reproduce lab.simular exactamente")


if __name__ == "__main__":
    test_paridad_local()
