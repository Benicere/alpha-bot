"""
AFUERA / PARES — etapa 1: diagnostico de los spreads, ANTES de backtestear.

La pregunta que decide si la familia tiene negocio no es "cuanto rindio" sino
**cuanto tarda el spread en volver**. Si la vida media es de meses, no hay
frecuencia; si es de dias, los costos se comen la ganancia. Ese trade-off es EL
problema del pairs trading y se mide, no se asume.

Este archivo no simula nada ni elige nada. Solo describe.

Correr:  .venv/Scripts/python.exe afuera/agentes/pares/diagnostico.py
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from afuera.agentes.pares import pares
from afuera.agentes.pares.datos_pares import cargar

warnings.filterwarnings("ignore")
AQUI = Path(__file__).resolve().parent


def cargar_par(a: str, b: str) -> pd.DataFrame:
    return cargar([a, b])


def diagnosticar(a: str, b: str, familia: str, razon: str) -> dict:
    px = cargar_par(a, b)
    if len(px) < 500:
        return {}
    pa, pb = px[a], px[b]
    s = pares.log_ratio(pa, pb)
    ra, rb = pa.pct_change(), pb.pct_change()

    eg = pares.engle_granger(pa, pb)

    # Mitad 1 / mitad 2: la estabilidad de la reversion importa mas que su nivel.
    mitad = len(px) // 2
    hl1 = pares.half_life(s.iloc[:mitad])
    hl2 = pares.half_life(s.iloc[mitad:])
    adf1 = pares.adf(s.iloc[:mitad])
    adf2 = pares.adf(s.iloc[mitad:])

    return {
        "par": f"{a}/{b}", "familia": familia,
        "desde": px.index[0].date(), "hasta": px.index[-1].date(),
        "anios": round((px.index[-1] - px.index[0]).days / 365.25, 1),
        "n": len(px),
        "corr_diaria": round(float(ra.corr(rb)), 3),
        "vol_spread_anual": round(float(s.diff().std() * np.sqrt(252)), 4),
        "hl_ratio": round(pares.half_life(s), 1),
        "adf_ratio": round(pares.adf(s), 2),
        "beta_eg": round(eg["beta_eg"], 3),
        "adf_eg": round(eg["adf_eg"], 2),
        "hl_eg": round(eg["hl_eg"], 1),
        "coint_5pct": eg["adf_eg"] < -3.34,
        "hl_m1": round(hl1, 1), "hl_m2": round(hl2, 1),
        "adf_m1": round(adf1, 2), "adf_m2": round(adf2, 2),
        "deriva_anual": round(float(s.iloc[-1] - s.iloc[0])
                              / ((px.index[-1] - px.index[0]).days / 365.25), 4),
        "razon": razon,
    }


def main():
    filas = []
    for a, b, fam, razon in pares.PARES:
        try:
            d = diagnosticar(a, b, fam, razon)
            if d:
                filas.append(d)
        except Exception as e:
            print(f"  {a}/{b} FALLO: {e}")

    df = pd.DataFrame(filas)
    df.to_csv(AQUI / "diagnostico.csv", index=False)

    pd.set_option("display.width", 220, "display.max_columns", 40)
    print("\n=== DIAGNOSTICO DE LOS SPREADS (log-ratio 1:1) ===")
    print(f"{len(df)} pares | historia media {df['anios'].mean():.1f} anios\n")
    cols = ["par", "familia", "anios", "corr_diaria", "vol_spread_anual",
            "hl_ratio", "adf_ratio", "hl_eg", "adf_eg", "coint_5pct",
            "hl_m1", "hl_m2", "deriva_anual"]
    print(df[cols].sort_values("hl_ratio").to_string(index=False))

    print("\n--- cuantos cointegran (Engle-Granger, muestra completa, 5%) ---")
    print(f"  {int(df['coint_5pct'].sum())} de {len(df)} "
          f"({df['coint_5pct'].mean():.0%})")
    print("\n--- vida media del spread (dias) ---")
    hl = df["hl_ratio"].replace(np.inf, np.nan).dropna()
    print(f"  mediana {hl.median():.0f} | p25 {hl.quantile(.25):.0f} | "
          f"p75 {hl.quantile(.75):.0f} | min {hl.min():.0f} | max {hl.max():.0f}")
    print(f"  con vida media < 30 dias: {(hl < 30).sum()} de {len(hl)}")
    print(f"  con vida media > 120 dias: {(hl > 120).sum()} de {len(hl)}")

    print("\n--- estabilidad de la vida media entre mitades ---")
    est = df[["par", "hl_m1", "hl_m2"]].copy()
    est["ratio"] = (est["hl_m2"] / est["hl_m1"]).round(2)
    print(est.sort_values("ratio").to_string(index=False))
    print(f"\nCSV -> {AQUI / 'diagnostico.csv'}")


if __name__ == "__main__":
    main()
