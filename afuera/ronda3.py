"""
AFUERA — ronda 3: el apalancamiento medido bien, y el candidato atacado.

## El error de la ronda 2 que esto corrige

El bloque B de `ronda2.py` decía medir "¿apalancar mueve la frontera?" y no lo
medía: a cada versión apalancada le pasaba `vol_target=0.10`. El vol targeting
escala la exposición HACIA ABAJO para alcanzar su objetivo de volatilidad, así
que deshacía el apalancamiento que el test acababa de aplicar. Por eso el CAGR
se estancaba en ~8,5% con 1,5×, 2× y 3× por igual: no era una frontera, era el
escalado cancelando el experimento.

Es la quinta aparición del patrón del proyecto —la herramienta mide algo
distinto de lo que dice medir— y esta vez la escribí yo, en la misma sesión en
que la nombré cuatro veces. Queda anotada.

Acá se apalanca SIN vol targeting, que es la única forma de que el factor
llegue efectivamente a la posición.

## Lo que se prueba

  A) Apalancamiento limpio sobre las estrategias de Sharpe alto. La pregunta
     real: risk parity da Sharpe 0,85 con CAGR 5,9% y caída -18%. A 1,5× eso
     debería dar ~9% con -27%. Si el Sharpe se mantiene, apalancar RECORRE la
     frontera (mismo premio por unidad de riesgo, más de las dos cosas). Si cae,
     apalancar DESTRUYE valor y no hay que hacerlo.

  B) El candidato que sobrevivió a la ronda 2 (risk parity y el ensemble),
     contra el 60/40 en cada mitad y con el apalancamiento que haga falta para
     igualar retornos. Comparar a igual RIESGO es la única comparación honesta:
     una estrategia con menos caída no es mejor si para conseguirla resigna
     todo el retorno.

Correr:  .venv/Scripts/python.exe -m afuera.ronda3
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
from afuera import mecanicas as M
from afuera.datos import cargar

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

CLASES = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]

# Costo de financiar el apalancamiento. Un broker cobra por prestarte plata; en
# el período 2006-2026 la tasa corta promedió ~2% anual. Ignorarlo haría ver al
# apalancamiento como gratis, que es exactamente el error que arruina este tipo
# de análisis. Se cobra sobre la parte prestada (factor - 1).
COSTO_FINANCIAR_ANUAL = 0.02


def simular_apalancado(close: pd.DataFrame, tw: pd.DataFrame, factor: float,
                       cobrar_financiacion: bool = True) -> pd.Series:
    """Apalanca de verdad: el factor llega a la posición, y se paga por él."""
    curva, _ = lab.simular(close, tw * factor, max_leverage=factor)
    if cobrar_financiacion and factor > 1.0:
        dias = np.arange(len(curva))
        costo_diario = COSTO_FINANCIAR_ANUAL * (factor - 1.0) / lab.TRADING_DAYS
        curva = curva * np.exp(-costo_diario * dias)
    return curva


def bloque_apalancamiento(close: pd.DataFrame) -> pd.DataFrame:
    bases = {
        "riskparity": M.risk_parity(close),
        "ens trend+mom+rp": M.ensemble(M.trend(close, 200),
                                       M.momentum_xs(close, 126, 3),
                                       M.risk_parity(close)),
        "trend200": M.trend(close, 200),
        "momXS 6m k2": M.momentum_xs(close, 126, 2),
    }
    filas = []
    for nombre, tw in bases.items():
        for f in (1.0, 1.25, 1.5, 2.0, 2.5, 3.0):
            m = lab.metricas(simular_apalancado(close, tw, f))
            if np.isfinite(m.get("sharpe", np.nan)):
                filas.append({"base": nombre, "x": f, **m})
    return pd.DataFrame(filas)


def bloque_a_igual_riesgo(close: pd.DataFrame) -> pd.DataFrame:
    """
    La comparación honesta: llevar cada estrategia al MISMO nivel de riesgo que
    el 60/40 y ver quién rinde más ahí.

    Se calcula el factor que iguala la volatilidad anualizada de la vara, se
    aplica (con su costo de financiación) y se comparan los retornos. Si a igual
    riesgo la estrategia sigue rindiendo menos, no hay nada: el Sharpe superior
    era un artefacto de tomar menos riesgo, algo que cualquiera puede hacer
    poniendo parte del capital en efectivo.
    """
    vara_w = M.pesos_fijos(close, {"SPY": 0.6, "TLT": 0.4})
    vara = lab.metricas(lab.simular(close, vara_w)[0])
    vol_objetivo = vara["vol"]

    bases = {
        "riskparity": M.risk_parity(close),
        "ens trend+mom+rp": M.ensemble(M.trend(close, 200),
                                       M.momentum_xs(close, 126, 3),
                                       M.risk_parity(close)),
        "trend200": M.trend(close, 200),
        "momXS 6m k2": M.momentum_xs(close, 126, 2),
    }
    filas = [{"estrategia": "VARA 60/40", "factor": 1.0, **vara}]
    for nombre, tw in bases.items():
        m1 = lab.metricas(lab.simular(close, tw)[0])
        f = vol_objetivo / m1["vol"] if m1["vol"] > 0 else 1.0
        f = min(f, 3.0)
        m = lab.metricas(simular_apalancado(close, tw, f))
        filas.append({"estrategia": nombre, "factor": round(f, 2), **m})
    return pd.DataFrame(filas)


def bloque_estabilidad_a_igual_riesgo(close: pd.DataFrame) -> pd.DataFrame:
    """Lo mismo, mitad por mitad. El criterio que mató al candidato anterior."""
    medio = close.index[len(close) // 2]
    out = []
    for et, tramo in (("mitad1", close.loc[:medio]), ("mitad2", close.loc[medio:])):
        d = bloque_a_igual_riesgo(tramo)
        d["mitad"] = et
        out.append(d)
    return pd.concat(out)


def main() -> int:
    close = cargar({t: t for t in CLASES}).dropna(how="any")
    print("=" * 92)
    print("  RONDA 3 — apalancamiento medido bien (sin vol targeting que lo cancele)")
    print("=" * 92)
    print(f"  {close.index[0].date()} -> {close.index[-1].date()} | "
          f"financiación {COSTO_FINANCIAR_ANUAL:.0%} anual sobre la parte prestada\n")

    apa = bloque_apalancamiento(close)
    apa.to_csv(SALIDA / "ronda3_apalancamiento.csv", index=False)
    v = apa[["base", "x", "cagr", "sharpe", "max_dd", "calmar", "vol"]].copy()
    for c in ("cagr", "max_dd", "vol"):
        v[c] = (v[c] * 100).round(1)
    print("  A) APALANCAMIENTO LIMPIO")
    print(v.round(2).to_string(index=False))

    print("\n" + "=" * 92)
    print("  B) A IGUAL RIESGO QUE EL 60/40 (el factor iguala la volatilidad)")
    print("=" * 92)
    ir = bloque_a_igual_riesgo(close)
    ir.to_csv(SALIDA / "ronda3_igual_riesgo.csv", index=False)
    v = ir[["estrategia", "factor", "cagr", "sharpe", "max_dd", "vol"]].copy()
    for c in ("cagr", "max_dd", "vol"):
        v[c] = (v[c] * 100).round(1)
    print(v.round(2).to_string(index=False))

    print("\n" + "=" * 92)
    print("  C) LO MISMO, MITAD POR MITAD (¿la ventaja es estable?)")
    print("=" * 92)
    est = bloque_estabilidad_a_igual_riesgo(close)
    est.to_csv(SALIDA / "ronda3_estabilidad.csv", index=False)
    piv = est.pivot(index="estrategia", columns="mitad", values="cagr") * 100
    piv["factor_m1"] = est[est.mitad == "mitad1"].set_index("estrategia")["factor"]
    piv["factor_m2"] = est[est.mitad == "mitad2"].set_index("estrategia")["factor"]
    print("\n  CAGR a igual riesgo (%):")
    print(piv.round(2).to_string())

    ganan = []
    vara1 = piv.loc["VARA 60/40", "mitad1"]
    vara2 = piv.loc["VARA 60/40", "mitad2"]
    for e in piv.index:
        if e == "VARA 60/40":
            continue
        if piv.loc[e, "mitad1"] > vara1 and piv.loc[e, "mitad2"] > vara2:
            ganan.append(e)
    print(f"\n  >>> Le ganan al 60/40 a igual riesgo EN AMBAS MITADES: "
          f"{ganan if ganan else 'NINGUNA'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
