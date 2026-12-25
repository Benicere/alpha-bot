"""
Bloque 1 — ¿La correlación baja de BTC contra lo tradicional es real y estable?

Esta es la pregunta que decide si la hipótesis entera tiene sentido. Si BTC se
mueve con el S&P, mezclarlo no diversifica: solo agrega volatilidad.

Tres cosas que se miden y que normalmente se confunden:

  1. Correlación promedio de retornos DIARIOS por sub-período. Es la que todos
     citan.
  2. Correlación de retornos MENSUALES. Si la diaria es baja pero la mensual es
     alta, la diversificación es una ilusión de alta frecuencia: en el horizonte
     que importa para una cartera, los activos sí se mueven juntos.
  3. Correlación CONDICIONAL a que el S&P se caiga fuerte (peor 5% de días). Es
     la única que importa de verdad: un diversificador que se descorrelaciona
     en calma y se correlaciona en el pánico no diversifica nada — es lo que
     pasó con casi todo en 2008 y en marzo de 2020.

Correr: .venv/Scripts/python.exe -m afuera.agentes.cripto_mas_trad.corr
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from afuera.datos import cargar

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

CONTRA = ["SPY", "QQQ", "EFA", "TLT", "IEF", "GLD", "DBC", "HYG"]
CRIPTO = ["BTC-USD", "ETH-USD"]

# Cortes elegidos por REGIMEN, no por conveniencia numérica:
#   2014-2017  cripto de nicho, sin instituciones
#   2018-2019  invierno cripto
#   2020-2021  covid + el bull extremo
#   2022-2023  el bear (y el año en que acciones y bonos cayeron juntos)
#   2024-2026  era de los ETF spot (BlackRock entra en enero 2024)
PERIODOS = [
    ("2014-2017", "2014-09-17", "2017-12-31"),
    ("2018-2019", "2018-01-01", "2019-12-31"),
    ("2020-2021", "2020-01-01", "2021-12-31"),
    ("2022-2023", "2022-01-01", "2023-12-31"),
    ("2024-2026", "2024-01-01", "2026-12-31"),
]


def main() -> int:
    px = cargar({t: t for t in CONTRA + CRIPTO[:1]})   # BTC tiene más historia
    px_eth = cargar({t: t for t in CONTRA + CRIPTO})

    print("=" * 88)
    print("  BLOQUE 1 — CORRELACIONES: ¿la materia prima para diversificar existe?")
    print("=" * 88)
    print(f"  BTC + tradicional: {px.index[0].date()} -> {px.index[-1].date()} "
          f"({len(px)} ruedas comunes, {(px.index[-1]-px.index[0]).days/365.25:.1f} años)")
    print(f"  +ETH:              {px_eth.index[0].date()} -> {px_eth.index[-1].date()} "
          f"({len(px_eth)} ruedas)")
    print("\n  ADVERTENCIA DE ALINEACIÓN: cripto cotiza 7 días, las bolsas 5. Al exigir")
    print("  que todos coticen el mismo día quedan solo ruedas hábiles, y el retorno")
    print("  del lunes de BTC contiene el fin de semana entero. Es el retorno que")
    print("  efectivamente cobrarías, pero hace al lunes más volátil que el resto.\n")

    r = px.pct_change().dropna()

    # --- 1) diaria por sub-período ---------------------------------------
    filas = []
    for et, ini, fin in PERIODOS:
        tramo = r.loc[ini:fin]
        if len(tramo) < 60:
            continue
        fila = {"periodo": et, "n_dias": len(tramo)}
        for c in CONTRA:
            fila[c] = float(tramo["BTC-USD"].corr(tramo[c]))
        filas.append(fila)
    tramo = r
    fila = {"periodo": "TODO", "n_dias": len(tramo)}
    for c in CONTRA:
        fila[c] = float(tramo["BTC-USD"].corr(tramo[c]))
    filas.append(fila)
    d = pd.DataFrame(filas)
    d.to_csv(SALIDA / "corr_diaria.csv", index=False)
    print("  A) Correlación de BTC con cada activo — retornos DIARIOS")
    print(d.round(3).to_string(index=False))

    # --- 2) mensual -------------------------------------------------------
    m = px.resample("ME").last().pct_change().dropna()
    filas = []
    for et, ini, fin in PERIODOS + [("TODO", "1900-01-01", "2100-01-01")]:
        tramo = m.loc[ini:fin]
        if len(tramo) < 12:
            continue
        fila = {"periodo": et, "n_meses": len(tramo)}
        for c in CONTRA:
            fila[c] = float(tramo["BTC-USD"].corr(tramo[c]))
        filas.append(fila)
    dm = pd.DataFrame(filas)
    dm.to_csv(SALIDA / "corr_mensual.csv", index=False)
    print("\n  B) Lo mismo con retornos MENSUALES (el horizonte que importa)")
    print(dm.round(3).to_string(index=False))

    # --- 3) condicional al pánico ----------------------------------------
    print("\n  C) Correlación CONDICIONAL: solo los días del peor 5% de SPY")
    print("     (¿el diversificador sigue siéndolo cuando hace falta?)")
    filas = []
    for et, ini, fin in PERIODOS + [("TODO", "1900-01-01", "2100-01-01")]:
        tramo = r.loc[ini:fin]
        if len(tramo) < 120:
            continue
        corte = tramo["SPY"].quantile(0.05)
        malos = tramo[tramo["SPY"] <= corte]
        fila = {"periodo": et, "n_dias_malos": len(malos),
                "spy_medio_%": float(malos["SPY"].mean() * 100),
                "btc_medio_%": float(malos["BTC-USD"].mean() * 100),
                "corr_btc_spy_en_panico": float(malos["BTC-USD"].corr(malos["SPY"])),
                "gld_medio_%": float(malos["GLD"].mean() * 100),
                "tlt_medio_%": float(malos["TLT"].mean() * 100)}
        filas.append(fila)
    dc = pd.DataFrame(filas)
    dc.to_csv(SALIDA / "corr_panico.csv", index=False)
    print(dc.round(3).to_string(index=False))

    # --- 4) rolling 252d --------------------------------------------------
    roll = pd.DataFrame({
        c: r["BTC-USD"].rolling(252).corr(r[c]) for c in ["SPY", "TLT", "GLD", "QQQ"]
    }).dropna()
    roll.to_csv(SALIDA / "corr_rolling_252d.csv")
    print("\n  D) Correlación rodante de 1 año — rango histórico")
    res = pd.DataFrame({"min": roll.min(), "p25": roll.quantile(.25),
                        "mediana": roll.median(), "p75": roll.quantile(.75),
                        "max": roll.max(), "ultima": roll.iloc[-1]})
    print(res.round(3).to_string())

    # --- 5) matriz completa del universo mezclado -------------------------
    r2 = px_eth.pct_change().dropna()
    mat = r2.corr()
    mat.to_csv(SALIDA / "corr_matriz.csv")
    print(f"\n  E) Matriz completa del universo mezclado ({px_eth.index[0].date()} en adelante)")
    print(mat.round(2).to_string())
    print(f"\n     corr(BTC, ETH) = {r2['BTC-USD'].corr(r2['ETH-USD']):.3f}"
          "   <- entre sí sí se mueven juntos, como en todo el resto del proyecto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
