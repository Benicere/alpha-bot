"""
AFUERA — segunda ronda: perseguir lo que apareció en la exploración libre.

La primera ronda dejó tres cosas sobre la mesa:

  1. La REVERSIÓN funciona y la primera pasada ni la miró. Da los CAGR más
     altos de las 1.328 corridas (15,3%) y en sectores aguanta 27,7 años. Paga
     con drawdowns de -47%. Vale mirarla en serio: ventanas, concentración,
     universos, y sobre todo si es estable en el tiempo.

  2. Hay una FRONTERA: Sharpe alto ↔ retorno bajo. El techo de Sharpe fue 0,90
     (minvar) y 0,87 (ensemble), ambos con CAGR de 5-7%. La pregunta obvia:
     apalancar eso, ¿mueve la frontera o solo la recorre? Si solo la recorre,
     no hay nada que hacer y conviene saberlo.

  3. Trend y reversión son opuestos por construcción — uno compra lo que sube,
     el otro lo que bajó. Si sus retornos no están correlacionados, la
     combinación puede ser mejor que cualquiera de los dos. Es la única forma
     conocida de mover una frontera sin apalancar.

Correr:  .venv/Scripts/python.exe -m afuera.ronda2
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
CLASES_MAS = ["SPY", "EFA", "EEM", "IEF", "TLT", "TIP", "LQD", "HYG",
              "GLD", "SLV", "DBC", "VNQ"]
SECTORES = ["XLE", "XLF", "XLK", "XLV", "XLP", "XLU", "XLI", "XLB", "XLY"]


def bloque_reversion(close: pd.DataFrame, uni: str) -> pd.DataFrame:
    """¿La reversión es real o fue un pico afortunado del grid?"""
    filas = []
    n = len(close.columns)
    for lb in (2, 3, 5, 7, 10, 15, 21):
        for k in (1, 2, 3, max(1, n // 3)):
            if k > n:
                continue
            for vt in (None, 0.15, 0.20):
                tw = M.reversion(close, lb, k)
                m = lab.metricas(lab.simular(close, tw, vol_target=vt)[0])
                if not np.isfinite(m.get("sharpe", np.nan)):
                    continue
                filas.append({"universo": uni, "lb": lb, "k": k,
                              "vt": vt or 0, **m})
    return pd.DataFrame(filas)


def bloque_apalancado(close: pd.DataFrame, uni: str) -> pd.DataFrame:
    """
    ¿Apalancar mueve la frontera o solo la recorre?

    Si al apalancar 2× una estrategia de Sharpe 0,87 el resultado se parece a
    otra de Sharpe 0,87 con el doble de retorno y el doble de caída, entonces
    apalancar no crea nada: mueve el punto a lo largo de la misma recta. El
    Sharpe se mantiene y el Calmar EMPEORA (los costos y el arrastre de la
    volatilidad no escalan lineal). Es la prueba directa.
    """
    bases = {
        "ens trend+mom+rp": M.ensemble(M.trend(close, 200),
                                       M.momentum_xs(close, 126, 3),
                                       M.risk_parity(close)),
        "riskparity": M.risk_parity(close),
        "minvar": M.min_varianza(close, 120, max(2, len(close.columns) // 2)),
        "momXS 6m k2": M.momentum_xs(close, 126, 2),
    }
    filas = []
    for nombre, tw in bases.items():
        for factor in (1.0, 1.5, 2.0, 3.0):
            # max_leverage del motor tiene que dejar pasar el apalancamiento
            curva, _ = lab.simular(close, M.apalancar(tw, factor),
                                   vol_target=0.10 if factor > 1 else None,
                                   max_leverage=factor)
            m = lab.metricas(curva)
            if not np.isfinite(m.get("sharpe", np.nan)):
                continue
            filas.append({"universo": uni, "base": nombre, "x": factor, **m})
    return pd.DataFrame(filas)


def bloque_combinado(close: pd.DataFrame, uni: str) -> pd.DataFrame:
    """
    Trend + reversión: ¿se cancelan o se complementan?

    Primero se mide la correlación entre los retornos de las dos estrategias.
    Si es baja o negativa, la mezcla tiene que dar mejor Sharpe que cualquiera
    de las dos por separado — es diversificación de SEÑAL, que es distinto de
    diversificación de activo y nadie la probó en el proyecto.
    """
    tr = M.trend(close, 200)
    rv = M.reversion(close, 5, 2)
    mom = M.momentum_xs(close, 126, 3)

    c_tr = lab.simular(close, tr)[0].pct_change().dropna()
    c_rv = lab.simular(close, rv)[0].pct_change().dropna()
    corr = float(c_tr.corr(c_rv))

    filas = [{"universo": uni, "mezcla": "corr(trend,rev)", "peso_rev": np.nan,
              "corr": corr, **{k: np.nan for k in ("cagr", "sharpe", "max_dd", "calmar")}}]

    for peso in (0.0, 0.25, 0.5, 0.75, 1.0):
        tw = tr * (1 - peso) + rv * peso
        for vt in (None, 0.15):
            m = lab.metricas(lab.simular(close, tw, vol_target=vt)[0])
            if not np.isfinite(m.get("sharpe", np.nan)):
                continue
            filas.append({"universo": uni,
                          "mezcla": f"trend+rev vt{int(vt*100) if vt else 0}",
                          "peso_rev": peso, "corr": corr, **m})

    # trend + momentum + reversión, la mezcla completa
    for vt in (None, 0.10, 0.15):
        tw = (tr + mom + rv) / 3
        m = lab.metricas(lab.simular(close, tw, vol_target=vt)[0])
        if np.isfinite(m.get("sharpe", np.nan)):
            filas.append({"universo": uni,
                          "mezcla": f"trend+mom+rev vt{int(vt*100) if vt else 0}",
                          "peso_rev": 0.33, "corr": corr, **m})
    return pd.DataFrame(filas)


def estabilidad(close: pd.DataFrame, tw: pd.DataFrame, nombre: str) -> dict:
    """El criterio que de verdad mata: ¿la ventaja existe en las dos mitades?"""
    medio = close.index[len(close) // 2]
    out = {"estrategia": nombre}
    for et, tramo in (("mitad1", close.loc[:medio]), ("mitad2", close.loc[medio:])):
        t = tw.reindex(tramo.index)
        m = lab.metricas(lab.simular(tramo, t)[0])
        out[f"{et}_cagr"] = m["cagr"]
        out[f"{et}_sharpe"] = m["sharpe"]
    return out


def main() -> int:
    print("=" * 96)
    print("  RONDA 2 — perseguir lo que apareció")
    print("=" * 96)

    universos = {"clases": CLASES, "clases+": CLASES_MAS, "sectores": SECTORES}
    px = {u: cargar({t: t for t in ts}).dropna(how="any") for u, ts in universos.items()}
    for u, c in px.items():
        print(f"  {u:9s} {len(c.columns):2d} activos | "
              f"{c.index[0].date()} -> {c.index[-1].date()}")

    # ---------------------------------------------------------- reversión
    rev = pd.concat([bloque_reversion(c, u) for u, c in px.items()])
    rev.to_csv(SALIDA / "ronda2_reversion.csv", index=False)
    print("\n" + "=" * 96)
    print("  A) REVERSIÓN a fondo — top 12 por Calmar")
    print("=" * 96)
    v = rev.sort_values("calmar", ascending=False).head(12)[
        ["universo", "lb", "k", "vt", "cagr", "sharpe", "max_dd", "calmar"]].copy()
    for c in ("cagr", "max_dd"):
        v[c] = (v[c] * 100).round(1)
    print(v.round(2).to_string(index=False))
    print(f"\n  Configs con Sharpe >= 0.60: {(rev.sharpe >= 0.60).sum()} de {len(rev)}")

    # -------------------------------------------------------- apalancado
    apa = pd.concat([bloque_apalancado(c, u) for u, c in px.items()])
    apa.to_csv(SALIDA / "ronda2_apalancado.csv", index=False)
    print("\n" + "=" * 96)
    print("  B) APALANCAMIENTO — ¿mueve la frontera o la recorre?")
    print("=" * 96)
    v = apa[["universo", "base", "x", "cagr", "sharpe", "max_dd", "calmar"]].copy()
    for c in ("cagr", "max_dd"):
        v[c] = (v[c] * 100).round(1)
    print(v.round(2).to_string(index=False))

    # -------------------------------------------------------- combinado
    comb = pd.concat([bloque_combinado(c, u) for u, c in px.items()])
    comb.to_csv(SALIDA / "ronda2_combinado.csv", index=False)
    print("\n" + "=" * 96)
    print("  C) TREND + REVERSIÓN — ¿se complementan?")
    print("=" * 96)
    corrs = comb[comb.mezcla == "corr(trend,rev)"][["universo", "corr"]]
    print("  Correlación entre los retornos de trend y reversión:")
    for _, r in corrs.iterrows():
        print(f"    {r['universo']:9s} {r['corr']:+.3f}")
    v = comb[comb.mezcla != "corr(trend,rev)"].sort_values(
        "sharpe", ascending=False).head(14)[
        ["universo", "mezcla", "peso_rev", "cagr", "sharpe", "max_dd", "calmar"]].copy()
    for c in ("cagr", "max_dd"):
        v[c] = (v[c] * 100).round(1)
    print("\n  Top 14 por Sharpe:")
    print(v.round(2).to_string(index=False))

    # ------------------------------------------------------- estabilidad
    print("\n" + "=" * 96)
    print("  D) ESTABILIDAD de los candidatos (la ventaja, en las dos mitades)")
    print("=" * 96)
    c = px["clases"]
    cands = {
        "trend200": M.trend(c, 200),
        "momXS 6m k2": M.momentum_xs(c, 126, 2),
        "rev 5d k2": M.reversion(c, 5, 2),
        "riskparity": M.risk_parity(c),
        "ens trend+mom+rp": M.ensemble(M.trend(c, 200), M.momentum_xs(c, 126, 3),
                                       M.risk_parity(c)),
        "ens trend+mom+rev": (M.trend(c, 200) + M.momentum_xs(c, 126, 3)
                              + M.reversion(c, 5, 2)) / 3,
        "VARA 60/40": M.pesos_fijos(c, {"SPY": 0.6, "TLT": 0.4}),
        "VARA hold SPY": M.hold(c, ["SPY"]),
    }
    est = pd.DataFrame([estabilidad(c, tw, n) for n, tw in cands.items()])
    for col in ("mitad1_cagr", "mitad2_cagr"):
        est[col] = (est[col] * 100).round(2)
    est[["mitad1_sharpe", "mitad2_sharpe"]] = est[["mitad1_sharpe", "mitad2_sharpe"]].round(2)
    print(est.to_string(index=False))
    est.to_csv(SALIDA / "ronda2_estabilidad.csv", index=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
