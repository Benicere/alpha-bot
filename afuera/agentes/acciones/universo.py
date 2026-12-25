"""
Arma los universos de la corrida y los describe. Se corre solo para inspeccionar.

Tres universos, no uno, porque la pregunta "los factores funcionan mejor sobre
acciones individuales" depende de CUANTAS acciones: rankear 5 mejores de 20 no
es lo mismo que 5 mejores de 100.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from afuera.agentes.acciones import datos_acciones as D
from afuera.agentes.acciones import mec_acciones as MA

REFS = ["SPY", "^GSPC", "^DJI", "VFINX", "^SP500TR", "RSP"]


def cargar_todo(refrescar: bool = False) -> pd.DataFrame:
    tickers = D.DOW + D.AMPLIACION + REFS
    return D.panel(tickers, refrescar=refrescar)


def universos(px: pd.DataFrame) -> dict[str, list[str]]:
    acciones = [c for c in px.columns if c not in REFS]
    inicio = {c: px[c].first_valid_index() for c in acciones}
    u = {
        # los 28 del enunciado
        "DOW28": [c for c in D.DOW if c in acciones],
        # todo lo que ya cotizaba en 1973 -> historia mas larga posible
        "LARGO": sorted([c for c, v in inicio.items() if v <= pd.Timestamp("1973-12-31")]),
        # todo lo que ya cotizaba en 1981 -> el universo mas ancho con 45 anios
        "ANCHO": sorted([c for c, v in inicio.items() if v <= pd.Timestamp("1981-12-31")]),
        # todo, con entrada escalonada (universo dinamico de verdad)
        "TODO": sorted(acciones),
    }
    return u


def describir(px: pd.DataFrame, u: dict[str, list[str]]) -> pd.DataFrame:
    filas = []
    for nombre, cols in u.items():
        sub = px[cols].dropna(how="all")
        ok = MA.elegibles(sub, 252)
        n = ok.sum(axis=1)
        n = n[n > 0]
        filas.append({
            "universo": nombre, "n_tickers": len(cols),
            "desde": sub.index[0].date(), "hasta": sub.index[-1].date(),
            "anios": round((sub.index[-1] - sub.index[0]).days / 365.25, 1),
            "elegibles_min": int(n.min()), "elegibles_med": int(n.median()),
            "elegibles_max": int(n.max()),
        })
    return pd.DataFrame(filas)


if __name__ == "__main__":
    px = cargar_todo()
    u = universos(px)
    print(describir(px, u).to_string(index=False))
    print("\nREFERENCIAS disponibles:")
    for r in REFS:
        if r in px.columns:
            s = px[r].dropna()
            print(f"  {r:10s} {s.index[0].date()} -> {s.index[-1].date()}")
        else:
            print(f"  {r:10s} NO DISPONIBLE")
    print("\nLARGO:", " ".join(u["LARGO"]))
    print("\nANCHO:", " ".join(u["ANCHO"]))
