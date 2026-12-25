"""
Bloque 9 - La tabla maestra. Todo contra todo, en todos los cortes, a igual riesgo.

Incluye la vara que mato al candidato de la ronda anterior de `afuera/`: tener
SPY y oro y no hacer nada. Si algo no le gana a ESO, no le gana a nada.

Correr: .venv/Scripts/python.exe -m afuera.agentes.cripto_mas_trad.resumen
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
from afuera.agentes.cripto_mas_trad.ataques import rets_de, vara, a_igual_riesgo, sin_bulls
from afuera.agentes.cripto_mas_trad.ataques3 import mezcla_dos_cajas
from afuera.agentes.cripto_mas_trad.correccion import caja_cripto

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent
TRAD = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]
TRAMOS = [("2014-2016", "2014-01-01", "2016-12-31"),
          ("2017-2019", "2017-01-01", "2019-12-31"),
          ("2020-2021", "2020-01-01", "2021-12-31"),
          ("2022-2026", "2022-01-01", "2026-12-31")]


def main() -> int:
    close = cargar({t: t for t in ["BTC-USD"] + TRAD})
    rv = vara(close)
    rc = caja_cripto(["BTC-USD"], close.index)
    idx = rv.index.intersection(rc.index)
    rv, rc = rv.loc[idx], rc.loc[idx]

    cand = {
        "PASIVA SPY solo": rets_de(close, M.pesos_fijos(close, {"SPY": 1.0}), rebalance=21),
        "PASIVA SPY+GLD 50/50": rets_de(close, M.pesos_fijos(close, {"SPY": .5, "GLD": .5}), rebalance=21),
        "PASIVA 60/40 + 10% BTC": rets_de(close, M.pesos_fijos(close, {"SPY": .54, "TLT": .36, "BTC-USD": .10}), rebalance=21),
        "PASIVA 60/40 + 20% BTC": rets_de(close, M.pesos_fijos(close, {"SPY": .48, "TLT": .32, "BTC-USD": .20}), rebalance=21),
        "ACTIVA MIX trend200 vt12": rets_de(close, M.trend(close, 200), vol_target=0.12),
        "ACTIVA MIX trend100 vt12": rets_de(close, M.trend(close, 100), vol_target=0.12),
        "ACTIVA solo trend-cripto": rc,
        "ACTIVA TRAD momXS 6m k2": rets_de(close[TRAD], M.momentum_xs(close[TRAD], 126, 2)),
        "MEZCLA 60/40 + 20% trend-cripto": mezcla_dos_cajas(rv, rc, 0.20),
        "MEZCLA 60/40 + 30% trend-cripto": mezcla_dos_cajas(rv, rc, 0.30),
        "MEZCLA 60/40 + 40% trend-cripto": mezcla_dos_cajas(rv, rc, 0.40),
    }

    filas = []
    cortes = TRAMOS + [("sin bulls", None, None), ("TODO", None, None)]
    for et, ini, fin in cortes:
        if et == "sin bulls":
            v, sel = sin_bulls(rv), sin_bulls
        elif et == "TODO":
            v, sel = rv, (lambda s: s)
        else:
            v = rv.loc[ini:fin]
            sel = lambda s, i=ini, f=fin: s.loc[i:f]
        m_v = motor.metricas_de_retornos(v)
        filas.append({"tramo": et, "cartera": "VARA 60/40", "factor": 1.0, **m_v})
        for nombre, r in cand.items():
            filas.append({"tramo": et, "cartera": nombre,
                          **a_igual_riesgo(sel(r.loc[idx]), v)})
    d = pd.DataFrame(filas)
    d.to_csv(SALIDA / "RESUMEN_maestro.csv", index=False)

    piv = d.pivot(index="cartera", columns="tramo", values="cagr") * 100
    orden = [c[0] for c in TRAMOS] + ["sin bulls", "TODO"]
    piv = piv[orden]
    print("=" * 110)
    print("  TABLA MAESTRA - CAGR % A IGUAL RIESGO QUE EL 60/40 DE CADA TRAMO")
    print(f"  {close.index[0].date()} -> {close.index[-1].date()} | BTC + 6 clases de activo")
    print("=" * 110)
    print(piv.round(2).to_string())

    print("\n  Sharpe (a igual riesgo, o sea proporcional al CAGR de arriba):")
    print(d.pivot(index="cartera", columns="tramo", values="sharpe")[orden].round(2).to_string())

    print("\n  MaxDD % (a igual riesgo):")
    print((d.pivot(index="cartera", columns="tramo", values="max_dd")[orden] * 100).round(1).to_string())

    base = piv.loc["VARA 60/40"]
    print("\n" + "=" * 110)
    print("  ¿QUIEN LE GANA AL 60/40 EN TODOS LOS CORTES, INCLUIDO 'SIN BULLS'?")
    print("=" * 110)
    for c in piv.index:
        if c == "VARA 60/40":
            continue
        gana = (piv.loc[c] > base).sum()
        marca = "SI " if gana == len(orden) else "no "
        print(f"   {marca} {c:34s} {gana}/{len(orden)} cortes   "
              f"(peor margen {min(piv.loc[c] - base):+.2f} pp)")

    spygld = piv.loc["PASIVA SPY+GLD 50/50"]
    print("\n  ¿Y contra 'SPY + oro y no hacer nada' (la vara que mato al candidato anterior)?")
    for c in piv.index:
        if "MEZCLA" not in c and "ACTIVA" not in c:
            continue
        gana = (piv.loc[c] > spygld).sum()
        marca = "SI " if gana == len(orden) else "no "
        print(f"   {marca} {c:34s} {gana}/{len(orden)} cortes   "
              f"(peor margen {min(piv.loc[c] - spygld):+.2f} pp)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
