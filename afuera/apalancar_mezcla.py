"""
¿Y si se apalanca la MEZCLA? El hueco que dejaron las rondas anteriores.

En `ronda3.py` se midió apalancamiento sobre risk parity, trend, momentum y un
ensemble — todas con Sharpe entre 0,55 y 0,84 — y el resultado fue que apalancar
RECORRE la frontera y destruye Sharpe. Pero nunca se apalancó la única
combinación que llegó viva, que tiene Sharpe 1,42.

La distinción importa y es aritmética, no opinión: apalancar multiplica retorno
y riesgo por el mismo factor, pero el costo de financiar es fijo. Cuanto más
alto el Sharpe base, menos pesa ese costo en relación a lo que se gana. Una
estrategia de Sharpe 0,84 apalancada 2× paga el mismo interés que una de 1,42,
pero recibe mucho menos a cambio.

Dos cosas que este script cuida y que arruinarían el resultado si no:

  1. **La media móvil de cripto se calcula sobre CALENDARIO de 7 días.** Es el
     bug que encontró el agente: la MA de 200 se calcula sobre filas, y si se
     alinea cripto con ETFs primero, quedan solo ruedas hábiles y 200 filas
     pasan a ser 280 días de calendario — otra estrategia. Acá la señal se
     calcula en el calendario propio de cripto y recién después se lee en días
     hábiles.

  2. **El apalancamiento se paga.** 2% anual sobre la parte prestada (la tasa
     corta promedio del período). Sin eso, apalancar parece gratis.

Correr:  .venv/Scripts/python.exe -m afuera.apalancar_mezcla
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from afuera import lab
from afuera.datos import cargar

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

MA = 200
VOL_TARGET = 0.30
VOL_WINDOW = 30
COSTO_CRIPTO = 0.0007
COSTO_ETF = 0.0003
FINANCIACION_ANUAL = 0.02


def caja_cripto() -> pd.Series:
    """
    El bot del VPS: BTC y ETH sobre su MA200, exposición a vol objetivo 30%.

    Se simula en el calendario de cripto (7 días/semana), que es donde el bot
    vive de verdad, y se devuelve la curva de equity para leerla después en
    ruedas hábiles.
    """
    px = cargar({"BTC-USD": "btc", "ETH-USD": "eth"}).dropna(how="any")
    señal = (px > px.rolling(MA).mean()).astype(float)
    n = señal.sum(axis=1).replace(0, np.nan)
    pesos = señal.div(n, axis=0).fillna(0.0)

    # vol targeting con la vol del portafolio, medida solo con pasado
    rets = px.pct_change().fillna(0.0)
    proxy = (pesos.shift(1) * rets).sum(axis=1)
    realizada = proxy.rolling(VOL_WINDOW).std() * np.sqrt(365)
    escala = (VOL_TARGET / realizada.replace(0.0, np.nan)).clip(upper=1.0)
    tw = pesos.mul(escala.shift(1).fillna(0.0), axis=0)

    curva, _ = lab.simular(px, tw, cost_per_side=COSTO_CRIPTO, trading_days=365)
    return curva


def caja_6040(indice: pd.DatetimeIndex) -> pd.Series:
    """60% SPY + 40% TLT, rebalanceo trimestral (lo que midió mejor)."""
    px = cargar({"SPY": "spy", "TLT": "tlt"}).dropna(how="any").reindex(indice).ffill()
    tw = pd.DataFrame(0.0, index=px.index, columns=px.columns)
    tw["SPY"], tw["TLT"] = 0.60, 0.40
    curva, _ = lab.simular(px, tw, rebalance=63, cost_per_side=COSTO_ETF)
    return curva


def mezclar(a: pd.Series, b: pd.Series, w_b: float,
            rebalance: int = 63) -> pd.Series:
    """
    Dos cajas, un reparto fijo, rebalanceo periódico.

    Entre rebalanceos cada caja corre sola y su peso deriva con su rendimiento
    —que es lo que pasa en la realidad si no se toca nada—; en el rebalanceo se
    vuelve al reparto objetivo.
    """
    ra, rb = a.pct_change().fillna(0.0), b.pct_change().fillna(0.0)
    n = len(ra)
    eq = np.ones(n)
    wa, wb = 1 - w_b, w_b
    for i in range(1, n):
        crec = 1.0 + wa * ra.iloc[i] + wb * rb.iloc[i]
        if crec <= 0:
            eq[i:] = 0.0
            break
        eq[i] = eq[i - 1] * crec
        wa = wa * (1 + ra.iloc[i]) / crec
        wb = wb * (1 + rb.iloc[i]) / crec
        if i % rebalance == 0:
            wa, wb = 1 - w_b, w_b
    return pd.Series(eq, index=ra.index)


def apalancar(curva: pd.Series, factor: float) -> pd.Series:
    """Apalanca una curva de equity y cobra la financiación de la parte prestada."""
    if factor == 1.0:
        return curva
    r = curva.pct_change().fillna(0.0) * factor
    costo = FINANCIACION_ANUAL * (factor - 1.0) / lab.TRADING_DAYS
    return pd.Series(np.cumprod(1 + r - costo), index=curva.index)


def main() -> int:
    cripto = caja_cripto()
    habiles = cargar({"SPY": "spy", "TLT": "tlt"}).dropna(how="any").index
    idx = habiles.intersection(cripto.index)
    cripto = cripto.reindex(idx).ffill()
    cripto = cripto / cripto.iloc[0]
    seis = caja_6040(idx)

    print("=" * 88)
    print("  ¿APALANCAR LA MEZCLA? — el hueco que dejaron las rondas anteriores")
    print("=" * 88)
    print(f"  {idx[0].date()} -> {idx[-1].date()}  ({(idx[-1]-idx[0]).days/365.25:.1f} años)")
    print(f"  Financiación: {FINANCIACION_ANUAL:.0%} anual sobre la parte prestada\n")

    filas = []
    for nombre, curva in (("60/40 solo", seis), ("bot cripto solo", cripto),
                          ("MEZCLA 70/30", mezclar(seis, cripto, 0.30))):
        for f in (1.0, 1.25, 1.5, 2.0, 2.5, 3.0):
            if nombre == "bot cripto solo" and f > 1.0:
                continue           # el proyecto prohíbe apalancar cripto
            m = lab.metricas(apalancar(curva, f))
            filas.append({"cartera": nombre, "x": f, **m})

    df = pd.DataFrame(filas)
    df.to_csv(SALIDA / "apalancar_mezcla.csv", index=False)
    v = df[["cartera", "x", "cagr", "sharpe", "max_dd", "calmar", "vol"]].copy()
    for c in ("cagr", "max_dd", "vol"):
        v[c] = (v[c] * 100).round(1)
    print(v.round(2).to_string(index=False))

    print("\n" + "=" * 88)
    print("  LO QUE IMPORTA: a igual CAÍDA que el 60/40 sin apalancar")
    print("=" * 88)
    base = lab.metricas(seis)
    dd_obj = abs(base["max_dd"])
    print(f"  El 60/40 sin apalancar cae {dd_obj*100:.1f}% y rinde {base['cagr']*100:.2f}%.")
    print("  ¿Cuánto rinde cada cartera apalancada hasta caer lo mismo?\n")
    for nombre, curva in (("60/40", seis), ("MEZCLA 70/30", mezclar(seis, cripto, 0.30))):
        mejor = None
        for f in np.arange(1.0, 3.01, 0.05):
            m = lab.metricas(apalancar(curva, f))
            if abs(m["max_dd"]) <= dd_obj:
                mejor = (f, m)
        if mejor:
            f, m = mejor
            print(f"    {nombre:14s} {f:.2f}x -> CAGR {m['cagr']*100:5.2f}%  "
                  f"caída {m['max_dd']*100:6.1f}%  Sharpe {m['sharpe']:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
