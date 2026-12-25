"""
El motor de simulación de carteras. UNO SOLO (Mandamiento 1).

## Por qué existe este archivo (09/09/2026)

Había cuatro copias del mismo motor —`patio_de_recreo/lab.py`, `afuera/lab.py` y
dos motores de agentes— sumando ~740 líneas de lógica repetida. Cada copia nació
para agregarle una capacidad a la anterior:

  - patio de recreo: impacto de mercado (capital, volumen, `impact_k`)
  - afuera:          días hábiles y costo por lado parametrizables
  - cripto+trad:     costo distinto POR ACTIVO (ETF 0,03% vs cripto 0,07%)
  - pares:           costo de préstamo de las patas cortas

Cuatro copias de un motor son cuatro oportunidades de que diverjan sin que nadie
lo note — y divergencia silenciosa entre una herramienta y lo que realmente
corre es, literalmente, el bug que apareció SEIS veces en este proyecto (el SL
del min_hold, el funding predicho, los SHORTs fantasma, el universo del carry,
el vol targeting que cancelaba el apalancamiento, la MA sobre filas en vez de
calendario).

Este archivo es la unión de las cuatro. Los módulos viejos quedan como envoltorios
delgados que solo fijan sus constantes, y `tests/test_simlab_paridad.py` verifica
que los cuatro produzcan curvas IDÉNTICAS a través suyo.

## El contrato temporal (lo que hace confiable a todo lo demás)

Los pesos de la fila `t` se aplican al retorno de `t+1`. La volatilidad para el
escalado se mide con datos hasta `t-1` (el `.shift(1)`). **Nunca se usa el día
que se opera.** Si alguien toca esto, el `test_sin_look_ahead` falla.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.fees import SLIPPAGE, SPOT_TAKER_FEE

# Defaults de cripto, que es de donde salió el motor original. Cada envoltorio
# pasa los suyos; acá están para que llamar a simular() sin parámetros haga algo
# definido en vez de adivinar. El costo es el de spot desde el 02/11/2026: antes
# era 0,0007, el fee de FUTUROS, que es el que cobró el patio de recreo (por eso
# los tests de paridad le pasan ese costo explícito en vez de usar este).
TRADING_DAYS = 365
COST_PER_SIDE = SPOT_TAKER_FEE + SLIPPAGE


def simular(close: pd.DataFrame,
            target_w: pd.DataFrame,
            rebalance: int = 1,
            cost_mult: float = 1.0,
            vol_target: float | None = None,
            vol_window: int = 30,
            max_leverage: float = 1.0,
            trading_days: int = TRADING_DAYS,
            costos: np.ndarray | float | None = None,
            capital: float | None = None,
            usd_vol: pd.DataFrame | None = None,
            impact_k: float = 0.1,
            borrow_annual: float = 0.0) -> tuple[pd.Series, dict]:
    """
    Simula una cartera con pesos objetivo. Devuelve (curva de equity, stats).

    `costos` acepta un escalar (mismo costo para todo) o un vector alineado con
    las columnas de `close` (costo por activo). `capital` + `usd_vol` activan el
    modelo de impacto de mercado; `borrow_annual` cobra el préstamo de las patas
    cortas. Todo lo que no se pasa, no se cobra.
    """
    rets = close.pct_change().fillna(0.0)
    dates, symbols = close.index, close.columns
    n = len(dates)

    # --- vol targeting: la escala se calcula SOLO con pasado ---------------
    scale = np.ones(n)
    if vol_target:
        port_ret_proxy = (target_w.shift(1) * rets).sum(axis=1)
        realized = port_ret_proxy.rolling(vol_window).std() * np.sqrt(trading_days)
        s = (vol_target / realized.replace(0.0, np.nan)).clip(upper=max_leverage)
        scale = s.shift(1).fillna(0.0).values      # shift: no usar la vol de hoy

    if costos is None:
        costos = COST_PER_SIDE
    cost_vec = (np.full(len(symbols), float(costos))
                if np.isscalar(costos) else np.asarray(costos, dtype=float))
    cost_vec = cost_vec * cost_mult

    equity = np.ones(n)
    w = np.zeros(len(symbols))
    turnover_total, n_rebal = 0.0, 0
    tw, rt = target_w.values, rets.values
    vol_arr = usd_vol.reindex(columns=symbols).values if usd_vol is not None else None
    expo = np.zeros(n)
    borrow_diario = borrow_annual / trading_days

    for i in range(1, n):
        r = rt[i]
        growth = 1.0 + float(np.dot(w, r))
        if growth <= 0:
            equity[i:] = 0.0
            break
        w = w * (1.0 + r) / growth
        equity[i] = equity[i - 1] * growth
        expo[i] = np.abs(w).sum()

        # El préstamo de las patas cortas se paga TODOS los días que la posición
        # está abierta, no solo al abrirla: es alquiler, no comisión.
        if borrow_diario:
            corto = float(np.abs(np.minimum(w, 0.0)).sum())
            if corto:
                equity[i] *= max(0.0, 1.0 - corto * borrow_diario)

        if (i - 1) % rebalance == 0:
            target = tw[i] * scale[i]
            delta = np.abs(target - w)
            turnover = float(delta.sum())
            cost = float(np.dot(delta, cost_vec))

            # Impacto de mercado: mover mucho contra poco volumen mueve el precio
            # en contra. Sin esto, un backtest promete rendimientos que solo
            # existen con capital infinitesimal.
            if vol_arr is not None and capital:
                notional = delta * capital * equity[i]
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


def metricas(curve: pd.Series, trading_days: int = TRADING_DAYS) -> dict:
    """Las métricas de siempre. `final` es el múltiplo sobre el capital inicial."""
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
    vol = float(d.std() * np.sqrt(trading_days))
    sharpe = float(d.mean() / d.std() * np.sqrt(trading_days)) if d.std() > 0 else np.nan
    down = d[d < 0].std()
    sortino = float(d.mean() / down * np.sqrt(trading_days)) if down and down > 0 else np.nan

    peak = curve.cummax()
    max_dd = float(((curve - peak) / peak).min())
    m = curve.resample("ME").last().pct_change().dropna()

    return {"cagr": cagr, "mensual": (1 + cagr) ** (1 / 12) - 1, "sharpe": sharpe,
            "sortino": sortino, "max_dd": max_dd,
            "calmar": cagr / abs(max_dd) if max_dd else np.nan, "vol": vol,
            "final": final, "meses_pos": float((m > 0).mean()) if len(m) else np.nan,
            "peor_mes": float(m.min()) if len(m) else np.nan}


def bootstrap(curve: pd.Series, n_runs: int = 3000, horizon: int = 365,
              block: int = 30, seed: int = 42) -> dict:
    """
    Años sintéticos por bloques CONTIGUOS.

    Los bloques importan: samplear días sueltos destruye el clustering de
    volatilidad y las rachas, y devuelve un drawdown optimista. Es el error que
    tenía el Monte Carlo viejo del proyecto, que decía 7,89% donde el modo
    bloque medía 13,9-15,2%.
    """
    r = curve.pct_change().dropna().values
    if len(r) < block * 3:
        return {}
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(horizon / block))
    starts = rng.integers(0, len(r) - block, size=(n_runs, nb))
    dd = np.empty(n_runs)
    fin = np.empty(n_runs)
    for i in range(n_runs):
        p = np.concatenate([r[s:s + block] for s in starts[i]])[:horizon]
        eq = np.cumprod(1 + p)
        pk = np.maximum.accumulate(eq)
        dd[i] = ((eq - pk) / pk).min()
        fin[i] = eq[-1] - 1
    return {"dd_p90": float(np.percentile(dd, 10)),
            "ret_p5": float(np.percentile(fin, 5)),
            "ret_p50": float(np.percentile(fin, 50)),
            "p_year_neg": float((fin < 0).mean()),
            "p_ruina50": float((dd <= -0.5).mean())}
