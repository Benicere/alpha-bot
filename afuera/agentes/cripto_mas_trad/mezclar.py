"""
Bloque 2 - Cripto MEZCLADO con tradicional. La corrida principal.

El proyecto exploro cripto por un lado (patio_de_recreo, BTC+ETH) y mercados
tradicionales por el otro (afuera/), y nunca los junto. Eso es un hueco de
metodo: la razon entera de diversificar es combinar cosas que no se mueven
juntas, y la tabla de correlaciones (bloque 1) muestra que BTC contra bonos da
~0 y contra acciones dio ~0 hasta 2019.

Lo que se prueba aca, todo sobre el MISMO periodo y con la MISMA vara:

  A) trend + vol targeting sobre el universo mezclado, contra solo-cripto,
     solo-tradicional y 60/40.
  B) 60/40 clasico con 1%, 2%, 5%, 10%, 20% de BTC (lo que hacen los asesores).
  C) momentum transversal sobre el universo mezclado.
  D) paridad de riesgo con cripto adentro.

Todo se reporta A IGUAL RIESGO que el 60/40 del mismo periodo, porque un Sharpe
alto con CAGR bajo no es ventaja: es tomar menos riesgo, algo que cualquiera
consigue dejando plata en el cajon.

Correr: .venv/Scripts/python.exe -m afuera.agentes.cripto_mas_trad.mezclar
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from afuera import mecanicas as M
from afuera.datos import cargar
from afuera.agentes.cripto_mas_trad import motor

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

TRAD = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]


# ------------------------------------------------------------- estrategias --
def catalogo(close: pd.DataFrame) -> dict:
    """nombre -> (pesos objetivo, kwargs para el motor)"""
    c = close
    out = {}
    for v in (50, 100, 200):
        out[f"trend{v}"] = (M.trend(c, v), {})
    for vt in (0.08, 0.10, 0.12, 0.15, 0.20, 0.30):
        out[f"trend200 vt{int(vt*100)}"] = (M.trend(c, 200), {"vol_target": vt})
        out[f"trend100 vt{int(vt*100)}"] = (M.trend(c, 100), {"vol_target": vt})
    out["trendmulti"] = (M.trend_multi(c), {})
    out["trendmulti vt12"] = (M.trend_multi(c), {"vol_target": 0.12})

    for lb, et in ((63, "3m"), (126, "6m"), (252, "12m")):
        for k in (1, 2, 3):
            out[f"momXS {et} k{k}"] = (M.momentum_xs(c, lb, k), {})
    out["momXS 6m k2 vt12"] = (M.momentum_xs(c, 126, 2), {"vol_target": 0.12})

    out["riskparity"] = (M.risk_parity(c), {})
    out["riskparity vt12"] = (M.risk_parity(c), {"vol_target": 0.12})
    out["rp+trend"] = (M.paridad_con_trend(c), {})
    out["rp+trend vt12"] = (M.paridad_con_trend(c), {"vol_target": 0.12})
    out["ens trend+mom+rp"] = (M.ensemble(M.trend(c, 200), M.momentum_xs(c, 126, 3),
                                          M.risk_parity(c)), {})
    out["hold igual"] = (M.hold(c), {})
    return out


def corridas(close: pd.DataFrame, etiqueta: str) -> pd.DataFrame:
    filas = []
    for nombre, (tw, kw) in catalogo(close).items():
        curva, st = motor.simular(close, tw, **kw)
        m = motor.metricas(curva)
        if np.isfinite(m.get("sharpe", np.nan)):
            filas.append({"universo": etiqueta, "estrategia": nombre,
                          "expo_media": st["expo_media"], **m})
    return pd.DataFrame(filas)


def rets_de(close, tw, **kw) -> pd.Series:
    curva, _ = motor.simular(close, tw, **kw)
    return curva.pct_change().dropna()


# ------------------------------------------------------- comparacion justa --
def tabla_igual_riesgo(close: pd.DataFrame, candidatos: dict,
                       rendir_efectivo: bool = False) -> pd.DataFrame:
    """
    Todo llevado a la volatilidad del 60/40 del mismo periodo.

    La vara se construye con SPY/TLT del propio close, asi que el periodo y
    los costos son identicos para todos.
    """
    vara_r = rets_de(close, M.pesos_fijos(close, {"SPY": 0.6, "TLT": 0.4}))
    vol_obj = float(vara_r.std() * np.sqrt(motor.TRADING_DAYS))
    filas = [{"estrategia": "VARA 60/40", "factor": 1.0,
              **motor.metricas_de_retornos(vara_r)}]
    for nombre, r in candidatos.items():
        r2, f = motor.escalar_a_vol(r, vol_obj, rendir_efectivo=rendir_efectivo)
        filas.append({"estrategia": nombre, "factor": round(f, 2),
                      **motor.metricas_de_retornos(r2)})
    return pd.DataFrame(filas)


def por_mitades(close: pd.DataFrame, construir, rendir_efectivo=False) -> pd.DataFrame:
    """
    Mitades. Las senales se calculan sobre el periodo ENTERO y despues se corta
    la serie de retornos: si se recortaran los precios antes, la segunda mitad
    arrancaria sin media movil de 200 dias y estaria midiendo otra cosa.
    """
    cand = construir(close)
    vara_r = rets_de(close, M.pesos_fijos(close, {"SPY": 0.6, "TLT": 0.4}))
    medio = close.index[len(close) // 2]
    filas = []
    for et, sel in (("mitad1", slice(None, medio)), ("mitad2", slice(medio, None))):
        v = vara_r.loc[sel]
        vol_obj = float(v.std() * np.sqrt(motor.TRADING_DAYS))
        filas.append({"mitad": et, "estrategia": "VARA 60/40", "factor": 1.0,
                      **motor.metricas_de_retornos(v)})
        for nombre, r in cand.items():
            r2, f = motor.escalar_a_vol(r.loc[sel], vol_obj,
                                        rendir_efectivo=rendir_efectivo)
            filas.append({"mitad": et, "estrategia": nombre, "factor": round(f, 2),
                          **motor.metricas_de_retornos(r2)})
    return pd.DataFrame(filas)


def imprimir(df: pd.DataFrame, cols=("estrategia", "factor", "cagr", "sharpe",
                                     "max_dd", "vol", "años")) -> None:
    v = df[[c for c in cols if c in df.columns]].copy()
    for c in ("cagr", "max_dd", "vol"):
        if c in v:
            v[c] = (v[c] * 100).round(2)
    print(v.round(2).to_string(index=False))


# ------------------------------------------------------------------- main ---
def construir_candidatos(close: pd.DataFrame) -> dict:
    """Los que van a la comparacion a igual riesgo. Uno por familia."""
    cripto = [c for c in close.columns if "-USD" in c]
    trad = [c for c in close.columns if "-USD" not in c]
    cand = {}
    cand["MIX trend200"] = rets_de(close, M.trend(close, 200))
    cand["MIX trend200 vt12"] = rets_de(close, M.trend(close, 200), vol_target=0.12)
    cand["MIX momXS 6m k2"] = rets_de(close, M.momentum_xs(close, 126, 2))
    cand["MIX riskparity"] = rets_de(close, M.risk_parity(close))
    cand["MIX rp+trend"] = rets_de(close, M.paridad_con_trend(close))
    cand["MIX ensemble"] = rets_de(close, M.ensemble(
        M.trend(close, 200), M.momentum_xs(close, 126, 3), M.risk_parity(close)))
    cc = close[cripto]
    cand["CRIPTO trend200 vt30"] = rets_de(cc, M.trend(cc, 200), vol_target=0.30)
    ct = close[trad]
    cand["TRAD trend200"] = rets_de(ct, M.trend(ct, 200))
    cand["TRAD momXS 6m k2"] = rets_de(ct, M.momentum_xs(ct, 126, 2))
    cand["TRAD riskparity"] = rets_de(ct, M.risk_parity(ct))
    for x in (0.01, 0.02, 0.05, 0.10, 0.20):
        w = {"SPY": 0.6 * (1 - x), "TLT": 0.4 * (1 - x), cripto[0]: x}
        cand[f"60/40 + {int(x*100)}% BTC"] = rets_de(close, M.pesos_fijos(close, w),
                                                     rebalance=21)
    return cand


def main() -> int:
    for etiqueta, cripto in (("BTC", ["BTC-USD"]),
                             ("BTC+ETH", ["BTC-USD", "ETH-USD"])):
        universo = cripto + TRAD
        close = cargar({t: t for t in universo})
        print("\n" + "=" * 100)
        print(f"  UNIVERSO MEZCLADO - {etiqueta}   {close.index[0].date()} -> "
              f"{close.index[-1].date()}  ({len(close)} ruedas = "
              f"{len(close)/252:.1f} anios)")
        print("  costos: 0,07% por lado en cripto | 0,03% en ETFs (por activo, no promediado)")
        print("=" * 100)

        partes = [corridas(close, "MIX (cripto+trad)")]
        if len(cripto) > 1:
            partes.append(corridas(close[cripto], "solo cripto"))
        partes.append(corridas(close[TRAD], "solo tradicional"))
        todo = pd.concat(partes, ignore_index=True)
        tag = "btc" if len(cripto) == 1 else "btceth"
        todo.to_csv(SALIDA / f"grid_{tag}.csv", index=False)
        print("\n  TOP 12 por Sharpe (sin ajustar riesgo todavia - esto NO decide nada)")
        v = todo.sort_values("sharpe", ascending=False).head(12)
        imprimir(v, ("universo", "estrategia", "cagr", "sharpe", "max_dd", "vol"))

        cand = construir_candidatos(close)
        ir = tabla_igual_riesgo(close, cand)
        ir.to_csv(SALIDA / f"igual_riesgo_{tag}.csv", index=False)
        print("\n  >>> A IGUAL RIESGO QUE EL 60/40 (efectivo sobrante al 0%, conservador)")
        imprimir(ir.sort_values("cagr", ascending=False))

        ir2 = tabla_igual_riesgo(close, cand, rendir_efectivo=True)
        ir2.to_csv(SALIDA / f"igual_riesgo_{tag}_efectivo2pct.csv", index=False)
        print("\n  >>> Lo mismo con el efectivo sobrante rindiendo 2% (simetrico)")
        imprimir(ir2.sort_values("cagr", ascending=False))

        mit = por_mitades(close, construir_candidatos)
        mit.to_csv(SALIDA / f"mitades_{tag}.csv", index=False)
        piv = mit.pivot(index="estrategia", columns="mitad", values="cagr") * 100
        pivs = mit.pivot(index="estrategia", columns="mitad", values="sharpe")
        piv.columns = [f"cagr_{c}" for c in piv.columns]
        piv["sharpe_m1"] = pivs["mitad1"]
        piv["sharpe_m2"] = pivs["mitad2"]
        corte = close.index[len(close) // 2].date()
        print(f"\n  >>> MITAD POR MITAD a igual riesgo (corte {corte}) - CAGR %")
        print(piv.round(2).to_string())
        v1 = piv.loc["VARA 60/40", "cagr_mitad1"]
        v2 = piv.loc["VARA 60/40", "cagr_mitad2"]
        ganan = [e for e in piv.index if e != "VARA 60/40"
                 and piv.loc[e, "cagr_mitad1"] > v1 and piv.loc[e, "cagr_mitad2"] > v2]
        print("\n  >>> LE GANAN AL 60/40 A IGUAL RIESGO EN AMBAS MITADES: "
              + (", ".join(ganan) if ganan else "NINGUNA"))

    return 0


if __name__ == "__main__":
    sys.exit(main())
