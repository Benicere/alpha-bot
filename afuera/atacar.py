"""
AFUERA — los ataques al ganador. Pasar los criterios no alcanza.

El proyecto ya se comió cuatro veces un resultado que parecía sólido y no lo
era. Estos son los tres ataques que el pre-registro no cubre y que hay que
hacer ANTES de creerle nada a `M2 mom6m k2`:

  A) ¿Es data mining? Se probaron 45 configuraciones. Con 45 intentos, un par
     "gana" por puro azar. La defensa no es el p-valor: es que la vecindad del
     ganador también funcione. Un pico aislado en un mar de configs malas es
     overfit; una meseta es una propiedad del mercado.

  B) ¿Es la estrategia o es el activo? Si el momentum termina comprando SPY y
     oro el 80% del tiempo, no descubrimos una mecánica: descubrimos una
     manera cara de tener SPY y oro. La prueba es comparar contra el hold de
     lo que efectivamente tiene.

  C) ¿Le gana a lo que ya corre? La comparación honesta contra el trend de
     cripto, con los asteriscos de cada uno a la vista.

Correr:  .venv/Scripts/python.exe -m afuera.atacar
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from afuera import estrategias as E
from afuera import lab
from afuera.datos import UNIVERSO, cargar


def ataque_a_vecindad(close: pd.DataFrame) -> pd.DataFrame:
    """
    A) ¿El ganador es un pico aislado o el centro de una meseta?

    Se barre el lookback en pasos finos alrededor de 6 meses y el k alrededor
    de 2. Si solo funciona en el punto exacto que ganó, es ruido con suerte.
    """
    filas = []
    for lb in (42, 63, 84, 105, 126, 147, 168, 189, 210, 252):
        for k in (1, 2, 3, 4):
            tw = E.momentum_xs(close, lb, k)
            m = lab.metricas(lab.simular(close, tw)[0])
            filas.append({"lookback_dias": lb, "meses": round(lb / 21), "k": k,
                          "cagr": m["cagr"], "sharpe": m["sharpe"],
                          "max_dd": m["max_dd"]})
    return pd.DataFrame(filas)


def ataque_es_la_estrategia_o_el_activo(close: pd.DataFrame) -> dict:
    """
    B) ¿Qué tiene puesto realmente, y le gana a simplemente tener eso?

    Se mide cuántos días estuvo en cada activo, y se compara contra el hold de
    los dos que más tuvo. Si el hold de esos dos rinde igual, la rotación no
    aporta nada y solo agrega costos.
    """
    tw = E.momentum_xs(close, 126, 2)
    dias_activo = (tw > 0).sum()
    pct = (dias_activo / (tw > 0).any(axis=1).sum() * 100).round(1)

    top2 = pct.nlargest(2).index.tolist()
    hold_top2 = E.hold(close, top2)

    m_estrategia = lab.metricas(lab.simular(close, tw)[0])
    m_hold = lab.metricas(lab.simular(close, hold_top2)[0])

    return {"pct_dias_por_activo": pct.sort_values(ascending=False),
            "top2": top2, "estrategia": m_estrategia, "hold_de_su_top2": m_hold}


def ataque_contra_lo_que_corre(close: pd.DataFrame) -> pd.DataFrame:
    """
    C) Contra el trend de cripto que está en el VPS.

    Los números de cripto NO se recalculan acá: son los publicados del backtest
    validado (CAGR 31,1% | Sharpe 1,18 | MaxDD -25,4%, datos al 07/08/2026).
    Se ponen al lado con sus asteriscos, que es lo único honesto: 6 años contra
    20,6, y un período que fue el mejor de la historia de su clase de activo.
    """
    tw = E.momentum_xs(close, 126, 2)
    m = lab.metricas(lab.simular(close, tw)[0])
    mv = lab.metricas(lab.simular(close, tw, vol_target=0.15)[0])
    m6040 = lab.metricas(lab.simular(close, E.sesenta_cuarenta(close))[0])
    mspy = lab.metricas(lab.simular(close, E.hold(close, ["SPY"]))[0])

    return pd.DataFrame([
        {"que": "Trend cripto BTC+ETH (lo que corre)", "cagr": 0.311,
         "sharpe": 1.18, "max_dd": -0.254, "años": 6.0,
         "asterisco": "el mejor período de su clase; 6 años; sesgo de supervivencia"},
        {"que": "M2 momentum 6m top-2", "cagr": m["cagr"], "sharpe": m["sharpe"],
         "max_dd": m["max_dd"], "años": 20.6,
         "asterisco": "incluye 2008, 2020 y 2022"},
        {"que": "M2 momentum 6m top-2 vt15", "cagr": mv["cagr"], "sharpe": mv["sharpe"],
         "max_dd": mv["max_dd"], "años": 20.6, "asterisco": "idem"},
        {"que": "VARA 60/40", "cagr": m6040["cagr"], "sharpe": m6040["sharpe"],
         "max_dd": m6040["max_dd"], "años": 20.6, "asterisco": "no requiere nada"},
        {"que": "VARA comprar SPY", "cagr": mspy["cagr"], "sharpe": mspy["sharpe"],
         "max_dd": mspy["max_dd"], "años": 20.6, "asterisco": "no requiere nada"},
    ])


def crisis(close: pd.DataFrame) -> pd.DataFrame:
    """Cómo se portó en los tres años que de verdad duelen."""
    tw = E.momentum_xs(close, 126, 2)
    curva, _ = lab.simular(close, tw)
    c6040, _ = lab.simular(close, E.sesenta_cuarenta(close))
    cspy, _ = lab.simular(close, E.hold(close, ["SPY"]))

    filas = []
    for año in range(2006, 2027):
        tramo = slice(f"{año}-01-01", f"{año}-12-31")
        def r(c):
            s = c.loc[tramo]
            return float(s.iloc[-1] / s.iloc[0] - 1) if len(s) > 20 else np.nan
        filas.append({"año": año, "momentum": r(curva), "60/40": r(c6040),
                      "SPY": r(cspy)})
    return pd.DataFrame(filas).dropna().set_index("año")


def main() -> int:
    close = cargar(UNIVERSO)

    print("=" * 78)
    print("  ATAQUE A — ¿pico aislado (overfit) o meseta (propiedad real)?")
    print("=" * 78)
    vec = ataque_a_vecindad(close)
    piv = vec.pivot(index="meses", columns="k", values="sharpe").round(2)
    print("\n  Sharpe por lookback (meses) x cantidad de activos (k):")
    print(piv.to_string())
    buenas = (vec.sharpe >= 0.70).sum()
    print(f"\n  Configs de la vecindad con Sharpe >= 0.70: {buenas} de {len(vec)}")
    vec.to_csv(Path(__file__).parent / "vecindad.csv", index=False)

    print("\n" + "=" * 78)
    print("  ATAQUE B — ¿es la estrategia o es tener SPY y oro?")
    print("=" * 78)
    b = ataque_es_la_estrategia_o_el_activo(close)
    print("\n  % de días invertido en cada activo:")
    for k, v in b["pct_dias_por_activo"].items():
        print(f"    {k:5s} {v:5.1f}%")
    print(f"\n  Sus dos activos más usados: {', '.join(b['top2'])}")
    print(f"    Estrategia (rota)   : CAGR {b['estrategia']['cagr']*100:5.2f}% | "
          f"Sharpe {b['estrategia']['sharpe']:.2f} | MaxDD {b['estrategia']['max_dd']*100:.1f}%")
    print(f"    Hold de esos dos    : CAGR {b['hold_de_su_top2']['cagr']*100:5.2f}% | "
          f"Sharpe {b['hold_de_su_top2']['sharpe']:.2f} | MaxDD {b['hold_de_su_top2']['max_dd']*100:.1f}%")

    print("\n" + "=" * 78)
    print("  ATAQUE C — contra lo que ya corre, con los asteriscos a la vista")
    print("=" * 78)
    c = ataque_contra_lo_que_corre(close)
    c["cagr"] = (c["cagr"] * 100).round(1)
    c["max_dd"] = (c["max_dd"] * 100).round(1)
    c["sharpe"] = c["sharpe"].round(2)
    print(c.to_string(index=False))

    print("\n" + "=" * 78)
    print("  AÑO POR AÑO (%) — dónde se gana la diferencia")
    print("=" * 78)
    an = (crisis(close) * 100).round(1)
    print(an.to_string())
    an.to_csv(Path(__file__).parent / "anual.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
