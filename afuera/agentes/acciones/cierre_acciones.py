"""
ACCIONES INDIVIDUALES — el cierre: decaimiento, capital minimo y descuento.

Tres preguntas que quedan despues de los ataques:

  1) DECAIMIENTO. Ningun factor le gana a la vara en los tres sub-periodos, y
     en todos los casos el que falla es el ultimo (2010-2026). Eso puede ser
     casualidad de donde cai el corte o puede ser una tendencia. Se mide decada
     por decada y con ventana rodante de 10 anios.

  2) CAPITAL MINIMO. El dueno del proyecto pidio explicitamente NO descartar
     nada por necesitar capital: hay que reportar el requisito. Se calcula
     contando las ordenes de verdad que genera cada estrategia y viendo a
     partir de que capital la comision fija deja de dominar.

  3) DESCUENTO POR SUPERVIVENCIA. Los CAGR de arriba estan medidos sobre 112
     empresas que llegaron vivas a 2026. El bloque A midio cuanto vale eso.
     Aca se le resta a los numeros finales, para que el resultado que se
     reporta sea el que un inversor podria haber tenido, no el que tuvo el que
     ya sabia quienes iban a sobrevivir.

Correr:  .venv/Scripts/python.exe -m afuera.agentes.acciones.cierre_acciones
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from afuera import lab
from afuera.agentes.acciones import atacar_acciones as A
from afuera.agentes.acciones import mec_acciones as MA
from afuera.agentes.acciones import universo as U

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

DECADAS = [("1970s", "1970-01-01", "1980-01-01"),
           ("1980s", "1980-01-01", "1990-01-01"),
           ("1990s", "1990-01-01", "2000-01-01"),
           ("2000s", "2000-01-01", "2010-01-01"),
           ("2010s", "2010-01-01", "2020-01-01"),
           ("2020s", "2020-01-01", "2026-12-31")]

# Comision fija tipica de un broker de EE.UU. accesible desde afuera (IBKR
# tiered/fixed tiene minimo ~1 USD por orden). Los brokers "sin comision"
# cobran igual por la via del peor precio de ejecucion; ese costo ya esta en el
# 0,05% por lado del motor. Este bloque mide el OTRO costo, el fijo, que es el
# que castiga al capital chico y no aparece en ningun backtest porcentual.
COMISION_FIJA = 1.0
CAPITALES = [2_000, 5_000, 10_000, 25_000, 50_000, 100_000, 1_000_000]


def ordenes_por_anio(close: pd.DataFrame, tw: pd.DataFrame,
                     rebalance: int = A.REBAL) -> float:
    """
    Cuenta ordenes de verdad, no turnover porcentual.

    En cada fecha de rebalanceo, una orden por cada papel cuyo peso objetivo
    cambia mas de 0,1% del capital. Es lo que efectivamente se le manda al
    broker, y es lo que multiplica la comision fija.
    """
    fechas = tw.index[1::rebalance]
    w = tw.loc[fechas]
    cambios = (w - w.shift(1)).abs() > 0.001
    anios = (tw.index[-1] - tw.index[0]).days / 365.25
    return float(cambios.sum().sum()) / anios


def bloque_decadas(close: pd.DataFrame, rf_d: pd.Series) -> pd.DataFrame:
    filas = []
    for et, a, b in DECADAS:
        tramo = close.loc[a:b]
        if len(tramo) < 500:
            continue
        d = A.bloque_igual_riesgo(tramo, A.tasa_libre(tramo.index), et, "ANCHO 112")
        filas.append(d)
    return pd.concat(filas)


def bloque_ventaja_rodante(close: pd.DataFrame, rf_d: pd.Series,
                           estrategias: list[str], anios: int = 10) -> pd.DataFrame:
    """
    Ventaja sobre la vara en ventanas rodantes de 10 anios, a igual riesgo
    DENTRO de cada ventana.

    Es mas exigente que partir en tres: si la ventaja existe solo en un tramo,
    la serie rodante lo muestra cruzando el cero y quedandose abajo.
    """
    cands = A.candidatos(close)
    curvas = {n: A.curva_de(close, tw)[0] for n, tw in cands.items()
              if n in estrategias + ["VARA hold EW"]}
    paso = 252 * 2
    ancho = 252 * anios
    filas = []
    idx = close.index
    for ini in range(0, len(idx) - ancho, paso):
        sl = slice(idx[ini], idx[ini + ancho])
        vara = curvas["VARA hold EW"].loc[sl]
        vol_obj = lab.metricas(vara / vara.iloc[0])["vol"]
        fila = {"desde": idx[ini].date(), "hasta": idx[ini + ancho].date()}
        base = lab.metricas(vara / vara.iloc[0])["cagr"]
        fila["vara_cagr"] = base
        for n, c in curvas.items():
            if n == "VARA hold EW":
                continue
            tramo = c.loc[sl]
            e = A.escalar_a_vol(tramo / tramo.iloc[0], vol_obj, rf_d)
            fila[n] = lab.metricas(e)["cagr"] - base
        filas.append(fila)
    return pd.DataFrame(filas)


def bloque_capital(close: pd.DataFrame) -> pd.DataFrame:
    cands = A.candidatos(close)
    filas = []
    for n, tw in cands.items():
        if n.startswith("LS "):
            continue
        opa = ordenes_por_anio(close, tw)
        activos = int((tw.iloc[-1] != 0).sum())
        fila = {"estrategia": n, "posiciones": activos, "ordenes_por_anio": round(opa),
                "costo_fijo_anual_usd": round(opa * COMISION_FIJA)}
        for cap in CAPITALES:
            fila[f"drag_{cap//1000}k"] = opa * COMISION_FIJA / cap
        filas.append(fila)
    return pd.DataFrame(filas)


def main() -> int:
    px = U.cargar_todo()
    unis = U.universos(px)
    close = px[unis["ANCHO"]].dropna(how="all")
    close28 = px[unis["DOW28"]].dropna(how="all")
    rf = A.tasa_libre(px.index)

    print("=" * 108)
    print("  1) DECADA POR DECADA — CAGR a igual riesgo contra la vara (ANCHO 112)")
    print("=" * 108)
    dec = bloque_decadas(close, rf)
    dec.to_csv(SALIDA / "decadas.csv", index=False)
    piv = dec.pivot(index="estrategia", columns="tramo", values="cagr_ir") * 100
    piv = piv[[e for e, _, _ in DECADAS if e in piv.columns]]
    vara = piv.loc["VARA hold EW"]
    dif = piv.subtract(vara, axis=1)
    dif["decadas_ganadas"] = (dif.drop(columns=[]) > 0).sum(axis=1)
    print("\n  CAGR a igual riesgo (%):")
    print(piv.round(1).to_string())
    print("\n  VENTAJA sobre la vara (puntos de CAGR):")
    print(dif.round(1).sort_values("decadas_ganadas", ascending=False).to_string())

    print("\n" + "=" * 108)
    print("  1b) LO MISMO EN DOW28 (donde el momentum se ve mejor)")
    print("=" * 108)
    dec28 = bloque_decadas(close28, rf)
    dec28["universo"] = "DOW28"
    dec28.to_csv(SALIDA / "decadas_dow28.csv", index=False)
    piv28 = dec28.pivot(index="estrategia", columns="tramo", values="cagr_ir") * 100
    piv28 = piv28[[e for e, _, _ in DECADAS if e in piv28.columns]]
    dif28 = piv28.subtract(piv28.loc["VARA hold EW"], axis=1)
    dif28["decadas_ganadas"] = (dif28 > 0).sum(axis=1)
    print("\n  VENTAJA sobre la vara (puntos de CAGR):")
    print(dif28.round(1).sort_values("decadas_ganadas", ascending=False).to_string())

    print("\n" + "=" * 108)
    print("  2) VENTANAS RODANTES DE 10 ANIOS — ventaja sobre la vara (ANCHO 112)")
    print("=" * 108)
    finalistas = ["mom 12-1 k10", "mom 12-1 k20", "rev 3m k20", "rev 1m k20",
                  "lowvol w252 k20", "combo mom+rev k10"]
    rod = bloque_ventaja_rodante(close, rf, finalistas)
    rod.to_csv(SALIDA / "ventaja_rodante.csv", index=False)
    v = rod.copy()
    for c in v.columns:
        if c not in ("desde", "hasta"):
            v[c] = (v[c] * 100).round(1)
    print(v.to_string(index=False))
    print("\n  Fraccion de ventanas con ventaja POSITIVA:")
    for f in finalistas:
        print(f"    {f:22s} {(rod[f] > 0).mean():.0%}   "
              f"(ultimas 5 ventanas: {(rod[f].tail(5) > 0).mean():.0%})")

    print("\n" + "=" * 108)
    print("  3) CAPITAL MINIMO — la comision fija que ningun backtest porcentual ve")
    print("=" * 108)
    cap = bloque_capital(close)
    cap.to_csv(SALIDA / "capital.csv", index=False)
    v = cap.copy()
    for c in v.columns:
        if c.startswith("drag_"):
            v[c] = (v[c] * 100).round(2)
    print(v.sort_values("ordenes_por_anio", ascending=False).to_string(index=False))
    print(f"\n  (drag en % anual del capital, con comision fija de "
          f"USD {COMISION_FIJA:.0f} por orden)")

    print("\n" + "=" * 108)
    print("  4) DESCUENTO POR SUPERVIVENCIA aplicado a los finalistas")
    print("=" * 108)
    sup = pd.read_csv(SALIDA / "supervivencia.csv")
    haircut_rsp = float(sup[sup.referencia.str.contains("partes iguales")]["brecha_pp"].iloc[0])
    haircut_vfinx = float(sup[sup.referencia.str.contains("VFINX")]["brecha_pp"].iloc[0])
    ir = pd.read_csv(SALIDA / "igual_riesgo.csv")
    ir = ir[(ir.universo == "ANCHO 112") & (ir.tramo == "1970-2026")]
    v = ir[["estrategia", "cagr_ir"]].copy()
    v["cagr_ir"] = v.cagr_ir * 100
    v["menos_haircut_RSP"] = v.cagr_ir - haircut_rsp
    v["menos_haircut_VFINX"] = v.cagr_ir - haircut_vfinx
    v["vs_SP500_11.5"] = v.menos_haircut_VFINX - 11.51
    print(f"  haircut medido: {haircut_rsp:.2f} pp (contra RSP, 2003-2026) | "
          f"{haircut_vfinx:.2f} pp (contra VFINX, 1980-2026)")
    print(v.sort_values("cagr_ir", ascending=False).round(2).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
