"""
AFUERA / PARES — motor de simulacion long/short.

## Por que hay un motor propio y no se usa `lab.simular` a secas

`lab.simular` acepta pesos negativos y los maneja bien, pero NO cobra el
prestamo de las acciones que se shortean. Para una estrategia long-only eso da
igual; para una que esta corta la mitad del capital el 100% del tiempo, es la
diferencia entre un backtest y una ficcion.

La regla del proyecto es que un motor parecido al validado miente sin avisar
(el SL del min_hold, el funding predicho, los SHORTs fantasma, el universo del
carry: cuatro veces el mismo patron). Asi que este motor es una COPIA literal
del bucle de `lab.simular` con un solo termino agregado, y `check_pares.py`
verifica que con `borrow_annual=0` produce exactamente la misma curva.

## Que cuesta shortear

0,5% anual sobre el nominal corto, por defecto. Es el rango tipico de un ETF o
una accion grande y liquida ("general collateral"). Para nombres dificiles de
prestar puede ser 5% o mas; ninguno de los pares de la lista lo es, pero el
estres de costos multiplica esto tambien.

Ademas hay que ser explicito con la exposicion: un par con +0,5 y -0,5 tiene
exposicion BRUTA 1,0 (es la plata que se mueve y sobre la que se pagan costos)
y exposicion NETA 0,0 (es la que corre riesgo de mercado). Las dos importan y
miden cosas distintas.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from afuera import lab  # noqa: E402

TRADING_DAYS = lab.TRADING_DAYS      # 252
COST_PER_SIDE = 0.0005               # 5 pb por lado: comision ~0 + medio spread
BORROW_ANNUAL = 0.005                # 0,5% anual sobre el nominal corto


def simular_ls(close: pd.DataFrame, target_w: pd.DataFrame, rebalance: int = 1,
               cost_mult: float = 1.0, vol_target: float | None = None,
               vol_window: int = 60, max_leverage: float = 1.0,
               trading_days: int = TRADING_DAYS,
               cost_per_side: float = COST_PER_SIDE,
               borrow_annual: float = BORROW_ANNUAL):
    """
    Igual que `lab.simular` mas el costo de prestamo de las patas cortas.

    Cableado temporal identico: los pesos de la barra t se aplican al retorno de
    t+1; la volatilidad del escalado se mide hasta t-1.
    """
    rets = close.pct_change().fillna(0.0)
    dates, symbols = close.index, close.columns
    n = len(dates)

    scale = np.ones(n)
    if vol_target:
        port_ret_proxy = (target_w.shift(1) * rets).sum(axis=1)
        realized = port_ret_proxy.rolling(vol_window).std() * np.sqrt(trading_days)
        s = (vol_target / realized.replace(0.0, np.nan)).clip(upper=max_leverage)
        scale = s.shift(1).fillna(0.0).values

    equity = np.ones(n)
    w = np.zeros(len(symbols))
    turnover_total, n_rebal = 0.0, 0
    cost_rate = cost_per_side * cost_mult
    borrow_daily = borrow_annual * cost_mult / trading_days
    tw, rt = target_w.values, rets.values
    bruta = np.zeros(n)
    neta = np.zeros(n)
    corta = np.zeros(n)

    for i in range(1, n):
        r = rt[i]
        growth = 1.0 + float(np.dot(w, r))
        if growth <= 0:
            equity[i:] = 0.0
            break
        # --- costo de prestamo: se paga por el nominal corto de AYER ---------
        short_expo = float(-np.minimum(w, 0.0).sum())
        equity[i] = equity[i - 1] * growth * (1.0 - borrow_daily * short_expo)
        w = w * (1.0 + r) / growth
        bruta[i] = float(np.abs(w).sum())
        neta[i] = float(w.sum())
        corta[i] = short_expo

        if (i - 1) % rebalance == 0:
            target = tw[i] * scale[i]
            turnover = float(np.abs(target - w).sum())
            equity[i] *= max(0.0, 1.0 - turnover * cost_rate)
            turnover_total += turnover
            n_rebal += 1
            w = target.copy()

    activos = bruta > 1e-9
    return pd.Series(equity, index=dates), {
        "turnover": turnover_total, "n_rebal": n_rebal,
        "bruta_media": float(np.mean(bruta[activos])) if activos.any() else 0.0,
        "neta_media_abs": float(np.mean(np.abs(neta[activos]))) if activos.any() else 0.0,
        "corta_media": float(np.mean(corta[activos])) if activos.any() else 0.0,
        "pct_dias_en_mercado": float(activos.mean())}


def pesos_de_senal(pos: pd.Series, hedge: pd.Series, a: str, b: str,
                   columnas) -> pd.DataFrame:
    """
    Traduce senal + hedge a pesos con exposicion BRUTA 1,0 cuando hay posicion.

    pos:    +1 = long spread (long A, short B) | -1 = al reves | 0 = afuera
    hedge:  cuantas unidades de B por unidad de A (1,0 = ratio simple)

    Se normaliza para que |wA| + |wB| = 1: asi todos los pares consumen el mismo
    capital y son comparables entre si. Sin normalizar, un par con beta 3 usaria
    el triple de plata que uno con beta 1 y el promedio del conjunto estaria
    dominado por el mas apalancado sin que nadie lo haya decidido.
    """
    h = hedge.abs().clip(lower=0.05, upper=5.0).fillna(1.0)
    denom = 1.0 + h
    wa = pos / denom
    wb = -pos * h / denom
    W = pd.DataFrame(0.0, index=pos.index, columns=columnas)
    W[a] = W[a].add(wa, fill_value=0.0)
    W[b] = W[b].add(wb, fill_value=0.0)
    return W.fillna(0.0)


def senal_zscore(z: pd.Series, entrada: float, salida: float,
                 stop: float | None = None) -> pd.Series:
    """
    Maquina de estados del pairs trading clasico, recorrida hacia adelante.

    Entra cuando |z| supera `entrada` (contra la desviacion: z alto = A caro =
    short A), sale cuando |z| vuelve por debajo de `salida`, y opcionalmente
    corta perdidas si |z| se va mas alla de `stop` — el caso del par que se
    rompe y no vuelve.

    Dos detalles que parecen menores y no lo son:

      - Tras un stop hay BLOQUEO hasta que |z| vuelva a la banda de salida. Sin
        eso, al dia siguiente |z| sigue arriba del umbral de entrada y la
        maquina reentra en el mismo trade que acaba de cortar: el stop no
        cortaria nada, solo pagaria costos.
      - Si el z SALTA de un extremo al otro sin pasar por el medio (gap), se da
        vuelta la posicion en vez de quedarse del lado equivocado.

    El estado en t se decide con el z de t, y el motor lo aplica al retorno de
    t+1. No hay look-ahead: nunca se mira z_{t+1}.
    """
    zv = z.values
    out = np.zeros(len(zv))
    estado, bloqueado = 0.0, False
    for i, x in enumerate(zv):
        if not np.isfinite(x):
            estado, bloqueado = 0.0, False
            out[i] = 0.0
            continue
        if bloqueado:
            if abs(x) <= salida:
                bloqueado = False
            out[i] = 0.0
            continue
        if estado == 0.0:
            if x > entrada:
                estado = -1.0            # A caro -> short A, long B
            elif x < -entrada:
                estado = 1.0             # A barato -> long A, short B
        else:
            if stop is not None and abs(x) >= stop:
                estado, bloqueado = 0.0, True
            elif abs(x) <= salida:
                estado = 0.0
            elif (estado > 0 and x > entrada) or (estado < 0 and x < -entrada):
                estado = -estado         # salto de extremo a extremo
        out[i] = estado
    return pd.Series(out, index=z.index)


def contar_trades(pos: pd.Series) -> int:
    """Numero de ENTRADAS (transiciones desde plano o cambio de lado)."""
    p = pos.fillna(0.0).values
    prev = np.concatenate([[0.0], p[:-1]])
    return int(((p != 0) & (p != prev)).sum())
