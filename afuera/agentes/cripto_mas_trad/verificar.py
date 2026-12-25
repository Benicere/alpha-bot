"""
Bloque 6 - Verificaciones finales antes de escribir nada.

Tres cosas quedaron abiertas y ninguna es cosmetica:

  1. EL REPARTO SE FUGO AL BORDE DEL GRID. En el walk-forward del bloque 5, las
     ultimas tres ventanas eligieron w=50%, que era el maximo que se ofrecia.
     Un optimo que se apoya contra el borde no es un optimo: es el grid diciendo
     "quiero mas". Es exactamente el patron que mato al lado SHORT en la campaña
     de re-derivacion. Hay que abrir el grid y ver donde para de verdad.

  2. ¿EL CALENDARIO HABIL ROMPE EL TREND DE CRIPTO? El patio midio el trend de
     BTC+ETH con velas de 365 dias (cripto cotiza los 7 dias). Aca, para poder
     mezclarlo con ETFs, se lo obligo a operar solo en ruedas habiles. Si eso
     cambia el resultado, la caja B de la mezcla NO es la estrategia que corre
     en el VPS y toda la comparacion mide otra cosa.

  3. LA VENTAJA VENTANA POR VENTANA. Ventanas de 3 años SIN solapamiento, que
     son las unicas que se pueden contar como observaciones separadas.

Correr: .venv/Scripts/python.exe -m afuera.agentes.cripto_mas_trad.verificar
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
from afuera.agentes.cripto_mas_trad.ataques import (rets_de, vara, a_igual_riesgo,
                                                    sin_bulls)
from afuera.agentes.cripto_mas_trad.ataques3 import mezcla_dos_cajas, cajas

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent
TRAD = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]


def bloque_w_abierto(close: pd.DataFrame) -> pd.DataFrame:
    rv, rc = cajas(close)
    filas = []
    for w in np.round(np.arange(0.0, 1.01, 0.05), 2):
        r = mezcla_dos_cajas(rv, rc, w)
        m = a_igual_riesgo(r, rv)
        m_sb = a_igual_riesgo(sin_bulls(r), sin_bulls(rv))
        m_22 = a_igual_riesgo(r.loc["2022":], rv.loc["2022":])
        filas.append({"w": w, "cagr_ir": m["cagr"], "sharpe": m["sharpe"],
                      "max_dd": m["max_dd"], "vol_sin_escalar": m["vol"] / m["factor"]
                      if m["factor"] else np.nan,
                      "factor": m["factor"],
                      "cagr_ir_sin_bulls": m_sb["cagr"],
                      "cagr_ir_2022_26": m_22["cagr"]})
    return pd.DataFrame(filas)


def bloque_calendario(close_eth: pd.DataFrame) -> None:
    """
    El trend de cripto, mismo periodo, con calendario de 7 dias y de 5.

    Si el numero no se parece, la 'caja B' de la mezcla no es lo que corre en el
    VPS y hay que decirlo en letras grandes.
    """
    cripto = ["BTC-USD", "ETH-USD"]
    px7 = cargar({t: t for t in cripto})           # solo cripto: los 7 dias
    px5 = close_eth[cripto]                         # alineado a ruedas habiles
    for et, px, td in (("7 dias (como el patio)", px7, 365),
                       ("5 dias (como aca)", px5, 252)):
        for desde in ("2017-11-09", "2020-06-01"):
            p = px.loc[desde:]
            curva, _ = motor.simular(p, M.trend(p, 200), vol_target=0.30,
                                     trading_days=td, costos=motor.COSTO_CRIPTO)
            m = motor.metricas(curva, trading_days=td)
            print(f"     {et:24s} desde {desde}: CAGR {m['cagr']:6.1%} | "
                  f"Sharpe {m['sharpe']:.2f} | MaxDD {m['max_dd']:6.1%} | "
                  f"{m['años']:.1f} años")


def bloque_ventanas_independientes(close: pd.DataFrame) -> pd.DataFrame:
    rv, rc = cajas(close)
    cand = {"60/40 + 20% trend-cripto": mezcla_dos_cajas(rv, rc, 0.20),
            "60/40 + 30% trend-cripto": mezcla_dos_cajas(rv, rc, 0.30),
            "MIX trend100 vt12": rets_de(close, M.trend(close, 100), vol_target=0.12),
            "solo trend-cripto": rc}
    filas = []
    n = 756       # 3 años
    for ini in range(0, len(rv) - n + 1, n):
        sl = slice(ini, ini + n)
        v = rv.iloc[sl]
        vol_obj = float(v.std() * np.sqrt(252))
        fila = {"desde": rv.index[ini].date(), "hasta": rv.index[ini + n - 1].date(),
                "VARA 60/40": float((1 + v).prod() ** (252 / n) - 1)}
        for nombre, r in cand.items():
            r2, _ = motor.escalar_a_vol(r.iloc[sl], vol_obj)
            fila[nombre] = float((1 + r2).prod() ** (252 / n) - 1)
        filas.append(fila)
    return pd.DataFrame(filas)


def main() -> int:
    close = cargar({t: t for t in ["BTC-USD"] + TRAD})
    close_eth = cargar({t: t for t in ["BTC-USD", "ETH-USD"] + TRAD})

    print("=" * 100)
    print("  1) EL REPARTO w CON EL GRID ABIERTO HASTA 100%")
    print("=" * 100)
    b = bloque_w_abierto(close)
    b.to_csv(SALIDA / "verif_1_w_abierto.csv", index=False)
    v = b.copy()
    for c in ("cagr_ir", "max_dd", "cagr_ir_sin_bulls", "cagr_ir_2022_26",
              "vol_sin_escalar"):
        v[c] = (v[c] * 100).round(2)
    print(v.round(2).to_string(index=False))
    print(f"\n     maximo periodo completo: w={b.loc[b.cagr_ir.idxmax(),'w']:.0%}")
    print(f"     maximo sin bulls:        w={b.loc[b.cagr_ir_sin_bulls.idxmax(),'w']:.0%}")
    print(f"     maximo 2022-2026:        w={b.loc[b.cagr_ir_2022_26.idxmax(),'w']:.0%}")

    print("\n" + "=" * 100)
    print("  2) ¿EL CALENDARIO HABIL ROMPE EL TREND DE CRIPTO?")
    print("=" * 100)
    bloque_calendario(close_eth)

    print("\n" + "=" * 100)
    print("  3) VENTANAS DE 3 AÑOS SIN SOLAPAR (CAGR % a igual riesgo)")
    print("=" * 100)
    w = bloque_ventanas_independientes(close)
    w.to_csv(SALIDA / "verif_3_ventanas.csv", index=False)
    v = w.copy()
    for c in v.columns[2:]:
        v[c] = (v[c] * 100).round(2)
    print(v.to_string(index=False))
    for c in w.columns[3:]:
        gana = (w[c] > w["VARA 60/40"]).sum()
        print(f"     {c:26s} gana {gana} de {len(w)} ventanas independientes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
