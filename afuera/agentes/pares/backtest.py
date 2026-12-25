"""
AFUERA / PARES — backtest de un par y de una cartera de pares.

## La exposicion, dicha en voz alta

Cada par abierto usa +w en una pata y -w en la otra con |wA|+|wB| = 1: la
exposicion BRUTA es 1,0 del capital asignado al par y la NETA es ~0. La bruta es
la plata que se mueve (y sobre la que se pagan comisiones y prestamo); la neta
es la que corre riesgo de mercado. Un backtest que reporta solo una de las dos
esconde la mitad del problema.

En la cartera de N pares, cada par recibe 1/N del capital, asi que la bruta
total es <= 1,0 y el resto queda en efectivo rindiendo CERO. Es deliberadamente
conservador: en la realidad el colateral de una cartera market-neutral rinde la
tasa corta. Se mide aparte cuanto cambia eso.

## Simplificacion declarada

La cartera se arma promediando los retornos diarios de los pares vivos, que
equivale a rebalancear a partes iguales entre pares todos los dias. El costo de
ese rebalanceo entre sleeves no esta cobrado; medido, es ~5 puntos basicos
anuales (turnover diario ~0,4% x 5 pb). Los costos DENTRO de cada par —que son
los que importan— si estan cobrados en el motor.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from afuera import lab
from afuera.agentes.pares import motor, pares
from afuera.agentes.pares.datos_pares import cargar

_CACHE: dict[tuple[str, str], pd.DataFrame] = {}


def precios(a: str, b: str) -> pd.DataFrame:
    k = (a, b)
    if k not in _CACHE:
        _CACHE[k] = cargar([a, b])
    return _CACHE[k]


def backtest_par(a: str, b: str, w_z: int = 60, entrada: float = 2.0,
                 salida: float = 0.5, hedge: int | None = None,
                 stop: float | None = None, cost_mult: float = 1.0,
                 borrow_annual: float = motor.BORROW_ANNUAL,
                 desde=None, hasta=None):
    """
    Un par, una config. Devuelve (curva, posicion, stats).

    hedge=None -> ratio 1:1 (log-ratio).
    hedge=W    -> beta de la regresion rodante de W dias (nunca del futuro).
    """
    px = precios(a, b)
    if desde is not None:
        px = px.loc[px.index >= pd.Timestamp(desde)]
    if hasta is not None:
        px = px.loc[px.index <= pd.Timestamp(hasta)]
    if len(px) < max(w_z, hedge or 0) + 260:
        return None, None, None

    pa, pb = px[a], px[b]
    if hedge is None:
        spread = pares.log_ratio(pa, pb)
        h = pd.Series(1.0, index=px.index)
    else:
        spread, h = pares.spread_hedgeado(pa, pb, hedge)

    z = pares.zscore(spread, w_z)
    pos = motor.senal_zscore(z, entrada, salida, stop)
    W = motor.pesos_de_senal(pos, h, a, b, px.columns)
    curva, st = motor.simular_ls(px, W, cost_mult=cost_mult,
                                 borrow_annual=borrow_annual)
    st["trades"] = motor.contar_trades(pos)
    st["anios"] = (px.index[-1] - px.index[0]).days / 365.25
    st["trades_mes"] = st["trades"] / (st["anios"] * 12)
    st["pct_en_mercado"] = float((pos != 0).mean())
    st["z"] = z
    return curva, pos, st


def _curva_de(R: pd.DataFrame) -> pd.Series:
    port = R.mean(axis=1, skipna=True).fillna(0.0)
    curva = (1.0 + port).cumprod()
    curva.iloc[0] = 1.0
    return curva


def cartera(lista, **kw):
    """
    Cartera equiponderada entre los pares VIVOS cada dia.

    Devuelve (curva, tabla_por_par, retornos_por_par).
    Un par que todavia no cotiza no aporta ni consume capital; uno que cotiza
    pero esta plano aporta 0% y SI consume su porcion (efectivo al 0%).
    """
    rets, filas = {}, []
    for p in lista:
        a, b = p[0], p[1]
        curva, pos, st = backtest_par(a, b, **kw)
        if curva is None:
            continue
        rets[f"{a}/{b}"] = curva.pct_change()
        m = lab.metricas(curva)
        filas.append({"par": f"{a}/{b}", "familia": p[2],
                      **{k: m[k] for k in ("cagr", "sharpe", "max_dd", "vol", "calmar")},
                      "trades": st["trades"], "trades_mes": st["trades_mes"],
                      "pct_en_mercado": st["pct_en_mercado"],
                      "bruta_media": st["bruta_media"], "anios": st["anios"]})
    if not rets:
        return None, pd.DataFrame(), pd.DataFrame()
    R = pd.DataFrame(rets).sort_index()
    return _curva_de(R), pd.DataFrame(filas), R


def cartera_de_columnas(R: pd.DataFrame, columnas) -> pd.Series:
    """Subcartera a partir de la matriz de retornos ya calculada.

    Existe para poder sortear miles de carteras de k pares sin re-simular: el
    resultado es identico a llamar a `cartera` con ese subconjunto, porque la
    cartera es el promedio de los retornos de los pares vivos.
    """
    sub = R[list(columnas)].dropna(how="all")
    if sub.empty:
        return None
    return _curva_de(sub)


def vara_6040(desde, hasta):
    """60% SPY + 40% TLT rebalanceado, mismos costos, mismo periodo."""
    px = cargar(["SPY", "TLT"])
    px = px.loc[(px.index >= pd.Timestamp(desde)) & (px.index <= pd.Timestamp(hasta))]
    w = pd.DataFrame({"SPY": 0.6, "TLT": 0.4}, index=px.index)
    curva, _ = motor.simular_ls(px, w, cost_per_side=motor.COST_PER_SIDE,
                                borrow_annual=0.0)
    return curva


COSTO_FINANCIAR_ANUAL = 0.02   # misma convencion que afuera/ronda3.py


def a_igual_riesgo(curva: pd.Series, vol_objetivo: float) -> tuple[pd.Series, float]:
    """
    Lleva una curva al nivel de volatilidad de la vara, cobrando el
    financiamiento de la parte prestada.

    Es la comparacion que exige el estandar: un Sharpe alto con CAGR bajo no es
    ventaja, es tomar menos riesgo. Y apalancar no es gratis — la tasa corta
    promedio del periodo fue ~2% anual, y no cobrarla es exactamente el error
    que arruino el bloque de apalancamiento de la ronda 2.
    """
    m = lab.metricas(curva)
    if not np.isfinite(m["vol"]) or m["vol"] <= 0:
        return curva, 1.0
    f = vol_objetivo / m["vol"]
    r = curva.pct_change().fillna(0.0)
    costo = COSTO_FINANCIAR_ANUAL * max(f - 1.0, 0.0) / lab.TRADING_DAYS
    esc = (1.0 + f * r - costo).cumprod()
    return esc, f
