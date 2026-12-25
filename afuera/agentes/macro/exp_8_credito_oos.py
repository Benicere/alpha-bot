"""
MACRO / TEST 8 - el credito fuera de la muestra que lo eligio.

El test 6 evaluo la senal LQD/IEF sobre 2007-2026, porque el panel incluia HYG y
HYG nace en 2007. Pero LQD e IEF nacen los dos el 30/07/2002. Hay cinco anios de
datos reales que NUNCA se miraron para elegir la ventana de 126 dias.

Eso es un fuera de muestra de verdad: no una particion arbitraria de los mismos
datos, sino un tramo que estuvo fisicamente ausente cuando se tomo la decision.
Es lo mas parecido a un experimento honesto que permite una serie de 24 anios, y
el proyecto ya sabe lo que pasa cuando no se hace: el sweep del 15/04 daba
PF 1,65 y el estricto 1,48, y despues resulto que era 0,85.

Ademas se prueba lo que el ataque G del test 6 dejo colgando: si LQD/IEF anda y
HYG/IEF no, entonces lo que la senal esta midiendo probablemente no es credito.
Se separan las dos cosas comparando contra parejas que aislan duracion
(LQD/TLT, IEF/SHY) y credito (HYG/IEF, HYG/LQD).

Correr: .venv/Scripts/python.exe -m afuera.agentes.macro.exp_8_credito_oos
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[3]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from afuera import lab                                    # noqa: E402
from afuera import mecanicas as M                         # noqa: E402
from afuera.datos import cargar                           # noqa: E402
from afuera.agentes.macro import comun as C               # noqa: E402
from afuera.agentes.macro.datos_macro import curva_efectivo  # noqa: E402
from afuera.agentes.macro.exp_5_permutacion import (     # noqa: E402
    cagr_igual_riesgo, duraciones, senal_falsa)

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent


def panel(tickers):
    """
    Carga SOLO los tickers pedidos.

    `afuera.datos.cargar` intersecta las fechas de todo lo que se le pasa. Pedir
    HYG aca recortaria la muestra a 2007 y borraria justo los cinco anios que
    este test existe para mirar - el fuera de muestra se evaporaria sin que nada
    avise. Por eso el panel de 24 anios y el panel con HYG se cargan aparte.
    """
    px = cargar({t: "" for t in list(tickers) + ["^IRX"]})
    px["CASH"] = curva_efectivo(px["^IRX"])
    return px


def medir(p, W, vol_obj, cagr_vara, cost_mult=1.0):
    R = p.pct_change().fillna(0.0).values
    r_cash = p["CASH"].pct_change().fillna(0.0).values
    anos = (p.index[-1] - p.index[0]).days / 365.25
    eq = C.simular_rapido(R, W, cost_per_side=lab.COST_PER_SIDE * cost_mult)
    m = lab.metricas(pd.Series(eq, index=p.index))
    c = cagr_igual_riesgo(eq, r_cash, anos, vol_obj)
    return {"cagr_ir": c, "vs_vara_pp": (c - cagr_vara) * 100,
            "sharpe": m["sharpe"], "max_dd": m["max_dd"], "cagr_crudo": m["cagr"]}


def contexto(p):
    W = M.pesos_fijos(p, {"SPY": 0.6, "TLT": 0.4}).values
    R = p.pct_change().fillna(0.0).values
    eq = pd.Series(C.simular_rapido(R, W), index=p.index)
    m = lab.metricas(eq)
    return m["vol"], m["cagr"], eq


def recortar(p, a, b):
    """Slice por fechas tolerando None en cualquiera de los dos extremos."""
    return p.loc[(a or str(p.index[0].date())):(b or str(p.index[-1].date()))]


def pesos(p, verde, cn, cd):
    col = {c: i for i, c in enumerate(p.columns)}
    W = np.zeros((len(p), p.shape[1]))
    for k, v in cn.items():
        W[verde, col[k]] += v
    for k, v in cd.items():
        W[~verde, col[k]] += v
    return W


def main() -> None:
    CN, CD = {"SPY": 1.0}, {"IEF": 1.0}
    cols_p = ["SPY", "TLT", "IEF", "SHY", "LQD", "CASH"]
    px = panel(["SPY", "TLT", "IEF", "SHY", "LQD"])

    # ================================================== 1) FUERA DE MUESTRA --
    print("=== TEST 8A: LQD/IEF v126 EN EL TRAMO QUE NO SE USO PARA ELEGIRLO ===")
    p_full = px[cols_p].dropna()
    ratio = p_full["LQD"] / p_full["IEF"]
    s = (ratio > ratio.rolling(126).mean()).shift(1).fillna(True).values.astype(bool)

    ventanas = [("2002-2026 TODO (24 anios)", None, None),
                ("2002-2007 FUERA DE MUESTRA", None, "2007-04-10"),
                ("2007-2026 la muestra que lo eligio", "2007-04-11", None)]
    filas = []
    for etiq, a, b in ventanas:
        sub = recortar(p_full, a, b)
        msk = p_full.index.isin(sub.index)
        vol, cagr_v, _ = contexto(sub)
        m = medir(sub, pesos(p_full, s, CN, CD)[msk], vol, cagr_v)
        anos = (sub.index[-1] - sub.index[0]).days / 365.25
        filas.append({"ventana": etiq, "anios": anos, "vara_cagr": cagr_v, **m})
    df = pd.DataFrame(filas)
    df.to_csv(SALIDA / "t8_oos.csv", index=False)
    print(df[["ventana", "anios", "vara_cagr", "cagr_ir", "vs_vara_pp", "sharpe",
              "max_dd"]].round(4).to_string(index=False))
    oos = float(df.loc[df.ventana.str.contains("FUERA"), "vs_vara_pp"].iloc[0])
    ins = float(df.loc[df.ventana.str.contains("eligio"), "vs_vara_pp"].iloc[0])
    print(f"\n  dentro de la muestra {ins:+.2f}pp  |  FUERA de la muestra {oos:+.2f}pp")

    # ============================== 2) BARRIDO DE VENTANAS EN CADA TRAMO -----
    print("\n=== TEST 8B: DONDE ESTA EL OPTIMO EN CADA TRAMO (salto de zona?) ===")
    print("(el criterio que mato a EXP-01 y al lado SHORT: si el mejor parametro")
    print(" cambia de lugar entre periodos, el parametro no existe)\n")
    filas = []
    for v in [40, 60, 80, 100, 126, 160, 200, 252]:
        r = p_full["LQD"] / p_full["IEF"]
        sv = (r > r.rolling(v).mean()).shift(1).fillna(True).values.astype(bool)
        fila = {"ventana": v}
        for etiq, a, b in [("2002-2007", None, "2007-04-10"),
                           ("2007-2014", "2007-04-11", "2014-06-30"),
                           ("2014-2020", "2014-07-01", "2020-06-30"),
                           ("2020-2026", "2020-07-01", None)]:
            sub = recortar(p_full, a, b)
            msk = p_full.index.isin(sub.index)
            vol, cagr_v, _ = contexto(sub)
            fila[etiq] = medir(sub, pesos(p_full, sv, CN, CD)[msk], vol,
                               cagr_v)["vs_vara_pp"]
        filas.append(fila)
    dfb = pd.DataFrame(filas)
    dfb.to_csv(SALIDA / "t8_zona.csv", index=False)
    print(dfb.round(2).to_string(index=False))
    print("\n  mejor ventana en cada tramo:")
    for c in dfb.columns[1:]:
        print(f"    {c}: v{int(dfb.loc[dfb[c].idxmax(),'ventana'])} "
              f"({dfb[c].max():+.2f}pp)   |  v126 dio {dfb.loc[dfb.ventana==126,c].iloc[0]:+.2f}pp")

    # ================================ 3) CREDITO O DURACION? ----------------
    print("\n=== TEST 8C: LA SENAL MIDE CREDITO O MIDE OTRA COSA? ===")
    print("(si es credito, HYG/IEF -alto rendimiento contra Tesoro- deberia ser")
    print(" la version MAS fuerte, no la mas debil)\n")
    px2 = panel(["SPY", "TLT", "IEF", "SHY", "LQD", "HYG"])
    p2 = px2[["SPY", "TLT", "IEF", "SHY", "LQD", "HYG", "CASH"]].dropna()
    print(f"  (panel con HYG: {p2.index[0].date()} -> {p2.index[-1].date()})
")
    vol, cagr_v, _ = contexto(p2)
    anos = (p2.index[-1] - p2.index[0]).days / 365.25
    rng = np.random.default_rng(20260907)
    filas = []
    parejas = [("LQD", "IEF", "credito grado inversion"),
               ("HYG", "IEF", "credito alto rendimiento (el mas puro)"),
               ("HYG", "LQD", "alto rendimiento vs grado inversion"),
               ("LQD", "TLT", "mezcla credito + duracion"),
               ("IEF", "SHY", "DURACION pura, sin credito"),
               ("SPY", "IEF", "acciones vs bonos (control: es solo tendencia)")]
    for a, b, desc in parejas:
        r = p2[a] / p2[b]
        sv = (r > r.rolling(126).mean()).shift(1).fillna(True).values.astype(bool)
        W = pesos(p2, sv, CN, CD)
        m = medir(p2, W, vol, cagr_v)
        largos = duraciones(pd.Series(~sv, index=p2.index))
        R = p2.pct_change().fillna(0.0).values
        rc = p2["CASH"].pct_change().fillna(0.0).values
        nulos = np.array([
            (cagr_igual_riesgo(
                C.simular_rapido(R, pesos(p2, ~senal_falsa(len(p2), largos, rng), CN, CD)),
                rc, anos, vol) - cagr_v) * 100 for _ in range(500)])
        filas.append({"senal": f"{a}/{b}", "que_es": desc,
                      "episodios": len(largos), **m,
                      "p_valor": float((nulos >= m["vs_vara_pp"]).mean())})
    dfc = pd.DataFrame(filas)
    dfc.to_csv(SALIDA / "t8_credito_o_duracion.csv", index=False)
    print(dfc[["senal", "que_es", "episodios", "cagr_ir", "sharpe", "vs_vara_pp",
               "p_valor"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
