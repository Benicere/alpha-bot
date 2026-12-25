"""
MACRO / TEST 3 - spread de credito, direccion de tasas y rotacion sectorial.

Tres senales exogenas distintas, todas en el mismo archivo porque comparten
estructura (un interruptor binario que conmuta entre dos carteras) y comparten
la misma limitacion fatal: la muestra es corta.

## 3A - Spread de credito

Cuando los bonos basura (HYG) rinden peor que los del Tesoro (TLT/IEF), el
mercado esta cobrando mas prima por riesgo: se supone que anticipa problemas.
Es la senal favorita de las mesas de riesgo porque el credito "se entera antes"
que las acciones.

  Version larga posible: LQD/IEF desde 2002 (credito de buena calidad).
  Version canonica: HYG/IEF desde 2007 (alto rendimiento) - 19 anios.

Umbral: el ratio contra su propia media movil (rodante, no estadistica global).

## 3B - Direccion de tasas

No el NIVEL sino el CAMBIO: el rendimiento a 10 anios por encima o por debajo de
su media movil. Tasas subiendo castiga a los bonos por aritmetica pura (el precio
baja cuando sube el rendimiento) y suele acompanar inflacion, donde el oro anda
bien. Es la senal con la muestra mas larga de las tres: 1970-2026.

## 3C - Rotacion sectorial

Defensivos (XLP, XLU, XLV) contra ciclicos (XLY, XLI, XLF) segun el regimen. Los
sectores existen desde diciembre de 1998: 27 anios. Se prueban los tres regimenes
como interruptor: curva, credito y direccion de tasas.

Correr: .venv/Scripts/python.exe -m afuera.agentes.macro.exp_3_credito_tasas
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
from afuera.agentes.macro.datos_macro import (            # noqa: E402
    curva_efectivo, panel_largo)

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent
VENTANAS = [21, 63, 126, 252]


def conmutar(precios: pd.DataFrame, verde: pd.Series,
             c_normal: dict, c_def: dict) -> pd.DataFrame:
    w = pd.DataFrame(0.0, index=precios.index, columns=precios.columns)
    en = verde.reindex(precios.index).fillna(True).astype(bool).values
    for k, v in c_normal.items():
        w.loc[en, k] += v
    for k, v in c_def.items():
        w.loc[~en, k] += v
    return w


def evaluar(nombre_bloque: str, precios: pd.DataFrame, senales: dict,
            combos: list, varas: dict, cash: pd.Series,
            archivo: str) -> pd.DataFrame:
    """Corre el grid senal x combo de carteras y mide la ventaja a igual riesgo."""
    idx = precios.index
    anos = (idx[-1] - idx[0]).days / 365.25
    print(f"\n{'='*76}\n=== {nombre_bloque} ===")
    print(f"{len(precios)} ruedas | {idx[0].date()} -> {idx[-1].date()} | "
          f"{anos:.1f} anios")

    print("\n--- EVENTOS de cada senal (episodios en rojo, no dias) ---")
    for n, s in senales.items():
        e = C.eventos(~s.reindex(idx).fillna(True).astype(bool))
        print(f"  {n:26s} episodios {e['n_episodios']:4d} ({e['n_episodios']/anos:4.1f}/anio) | "
              f"rojo {e['pct_tiempo']:5.1%} del tiempo | mediana {e['duracion_mediana_d']:5.0f}d")

    curvas = {k: lab.simular(precios, v)[0] for k, v in varas.items()}
    vara = list(varas)[0]
    vol_obj = lab.metricas(curvas[vara])["vol"]
    tramos = C.cortes(idx, 3)

    def por_tramo(cur):
        out = {}
        for j, (a, b) in enumerate(tramos, 1):
            sc = cash.loc[a:b] / cash.loc[a:b].iloc[0]
            v = curvas[vara].loc[a:b]
            v = v / v.iloc[0]
            mv = lab.metricas(v)
            e, _ = C.escalar_a_vol(cur.loc[a:b] / cur.loc[a:b].iloc[0], sc, mv["vol"])
            out[f"t{j}_pp"] = (lab.metricas(e)["cagr"] - mv["cagr"]) * 100
        return out

    filas = []
    for k, cur in curvas.items():
        esc, f = C.escalar_a_vol(cur, cash, vol_obj)
        m, mi = lab.metricas(cur), lab.metricas(esc)
        filas.append({"estrategia": k, "tipo": "vara", "cagr": m["cagr"],
                      "sharpe": m["sharpe"], "max_dd": m["max_dd"], "factor": f,
                      "cagr_ir": mi["cagr"], "sharpe_ir": mi["sharpe"],
                      "dd_ir": mi["max_dd"], **por_tramo(cur)})

    for sn, s in senales.items():
        for cn, cd, etiqueta in combos:
            w = conmutar(precios, s, cn, cd)
            cur, _ = lab.simular(precios, w)
            esc, f = C.escalar_a_vol(cur, cash, vol_obj)
            m, mi = lab.metricas(cur), lab.metricas(esc)
            filas.append({"estrategia": f"{sn} -> {etiqueta}", "tipo": "senal",
                          "senal": sn, "carteras": etiqueta,
                          "cagr": m["cagr"], "sharpe": m["sharpe"],
                          "max_dd": m["max_dd"], "factor": f,
                          "cagr_ir": mi["cagr"], "sharpe_ir": mi["sharpe"],
                          "dd_ir": mi["max_dd"], "cambios": C.n_cambios(w),
                          **por_tramo(cur)})

    df = pd.DataFrame(filas)
    base = float(df.loc[df.estrategia == vara, "cagr_ir"].iloc[0])
    df["vs_vara_pp"] = (df["cagr_ir"] - base) * 100
    df["min_tramo_pp"] = df[["t1_pp", "t2_pp", "t3_pp"]].min(axis=1)
    df.to_csv(SALIDA / archivo, index=False)

    cols = ["estrategia", "cagr_ir", "sharpe_ir", "dd_ir", "vs_vara_pp",
            "t1_pp", "t2_pp", "t3_pp", "min_tramo_pp"]
    print(f"\n--- VARAS + TOP 12 por ventaja a igual riesgo ({len(df)-len(varas)} configs) ---")
    print(df[df.tipo == "vara"][cols].round(3).to_string(index=False))
    print(df[df.tipo == "senal"].sort_values("vs_vara_pp", ascending=False)[cols]
          .head(12).round(3).to_string(index=False))
    d = df[df.tipo == "senal"]
    print(f"\n  con ventaja>0 en los 3 tramos: {int((d.min_tramo_pp>0).sum())} de {len(d)}"
          f"   |  mejor peor-tramo: {d.min_tramo_pp.max():+.2f}pp")
    return df


def main() -> None:
    # ------------------------------------------------ 3B: direccion de tasas -
    precios, macro = panel_largo()
    cash = precios["CASH"]
    senales = {}
    for v in VENTANAS:
        # verde = tasas BAJANDO (10a por debajo de su media) -> bonos favorecidos
        senales[f"tasas bajan v{v}"] = (
            macro["y10a"] < macro["y10a"].rolling(v).mean()).shift(1)
    combos = [
        ({"BONO10": 1.0}, {"ACCIONES": 1.0}, "bonos|acciones"),
        ({"BONO10": 1.0}, {"CASH": 1.0}, "bonos|efectivo"),
        ({"ACCIONES": 0.6, "BONO10": 0.4}, {"ACCIONES": 1.0}, "6040|acciones"),
        ({"ACCIONES": 1.0}, {"CASH": 1.0}, "acciones|efectivo"),
    ]
    varas = {"VARA 60/40": M.pesos_fijos(precios, {"ACCIONES": 0.6, "BONO10": 0.4}),
             "hold acciones": M.pesos_fijos(precios, {"ACCIONES": 1.0}),
             "hold bonos": M.pesos_fijos(precios, {"BONO10": 1.0})}
    evaluar("3B - DIRECCION DE TASAS (1970-2026)", precios, senales, combos,
            varas, cash, "t3b_tasas.csv")

    # -------------------------------------------------- 3A: spread de credito
    px = cargar({t: "" for t in ["SPY", "TLT", "IEF", "LQD", "HYG", "GLD", "^IRX"]})
    px["CASH"] = curva_efectivo(px["^IRX"])
    p = px[["SPY", "TLT", "IEF", "LQD", "HYG", "GLD", "CASH"]].dropna()
    sen = {}
    for v in VENTANAS:
        r_hyg = p["HYG"] / p["IEF"]
        r_lqd = p["LQD"] / p["IEF"]
        sen[f"HYG/IEF v{v}"] = (r_hyg > r_hyg.rolling(v).mean()).shift(1)
        sen[f"LQD/IEF v{v}"] = (r_lqd > r_lqd.rolling(v).mean()).shift(1)
    combos2 = [
        ({"SPY": 1.0}, {"CASH": 1.0}, "SPY|efectivo"),
        ({"SPY": 1.0}, {"IEF": 1.0}, "SPY|IEF"),
        ({"SPY": 0.6, "TLT": 0.4}, {"CASH": 1.0}, "6040|efectivo"),
        ({"SPY": 0.6, "TLT": 0.4}, {"IEF": 1.0}, "6040|IEF"),
        ({"SPY": 1.0}, {"SPY": 0.6, "TLT": 0.4}, "SPY|6040"),
    ]
    varas2 = {"VARA 60/40": M.pesos_fijos(p, {"SPY": 0.6, "TLT": 0.4}),
              "hold SPY": M.pesos_fijos(p, {"SPY": 1.0}),
              "hold IEF": M.pesos_fijos(p, {"IEF": 1.0})}
    evaluar("3A - SPREAD DE CREDITO (2007-2026)", p, sen, combos2, varas2,
            p["CASH"], "t3a_credito.csv")

    # ---------------------------------------------- 3C: rotacion sectorial ---
    sect = ["XLP", "XLU", "XLV", "XLY", "XLI", "XLF", "XLE", "XLK", "XLB"]
    ps = cargar({t: "" for t in sect + ["SPY", "TLT", "IEF", "LQD", "^IRX", "^TNX"]})
    ps["CASH"] = curva_efectivo(ps["^IRX"])
    pend = cargar({"^TNX": "", "^IRX": ""})
    pend = (pend["^TNX"] - pend["^IRX"]).reindex(ps.index).ffill()
    cols = sect + ["SPY", "TLT", "IEF", "CASH"]
    ps2 = ps[cols].dropna()
    pend = pend.reindex(ps2.index)
    tnx = ps["^TNX"].reindex(ps2.index)
    lqd_ief = (ps["LQD"] / ps["IEF"]).reindex(ps2.index)

    sen3 = {"curva normal (>0)": (pend > 0).shift(1),
            "curva normal (>0.5)": (pend > 0.5).shift(1)}
    for v in (63, 252):
        sen3[f"credito LQD/IEF v{v}"] = (lqd_ief > lqd_ief.rolling(v).mean()).shift(1)
        sen3[f"tasas bajan v{v}"] = (tnx < tnx.rolling(v).mean()).shift(1)

    cic = {"XLY": 1 / 3, "XLI": 1 / 3, "XLF": 1 / 3}
    defe = {"XLP": 1 / 3, "XLU": 1 / 3, "XLV": 1 / 3}
    combos3 = [
        (cic, defe, "ciclicos|defensivos"),
        (defe, cic, "defensivos|ciclicos (control invertido)"),
        (cic, {"CASH": 1.0}, "ciclicos|efectivo"),
        ({"SPY": 1.0}, defe, "SPY|defensivos"),
    ]
    varas3 = {"VARA 60/40": M.pesos_fijos(ps2, {"SPY": 0.6, "TLT": 0.4}),
              "hold SPY": M.pesos_fijos(ps2, {"SPY": 1.0}),
              "hold defensivos": M.pesos_fijos(ps2, defe),
              "hold ciclicos": M.pesos_fijos(ps2, cic)}
    evaluar("3C - ROTACION SECTORIAL (2002-2026, la limita TLT/LQD)", ps2, sen3, combos3, varas3,
            ps2["CASH"], "t3c_sectores.csv")


if __name__ == "__main__":
    main()
