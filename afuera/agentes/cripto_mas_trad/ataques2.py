"""
Bloque 4 - Los ataques que deciden.

El bloque 3 dejo al trend sobre el universo mezclado en pie: sobrevive sacar los
bulls y le gana al 60/40 en 2022-2026. Antes de escribir "hallazgo" hay que
descartar las tres explicaciones aburridas:

  I) LA CAJA SIMPLE. Si tener 60/40 en una cuenta y el trend de cripto que ya
     corre en otra, sin ninguna maquinaria conjunta, da lo mismo, entonces el
     "trend multi-activo mezclado" no aporta nada: es una forma complicada de
     hacer una suma. Esta es la version de "¿es la estrategia o es el activo?"
     adaptada a esta hipotesis.
  J) EL UNIVERSO CON ETH, que es 3 años mas corto pero es el que el bot podria
     operar hoy (ya tiene BTC y ETH).
  K) WALK-FORWARD DE PARAMETRO. En el patio, elegir la ventana con el pasado y
     medir en el futuro bajo el CAGR de cripto de 32% a 9,7%. Hay que hacerle lo
     mismo a esto.
  L) LA VARA EN SU PERIODO LARGO. ¿El 60/40 de 2014-2026 es una vara floja
     comparada con el de 2006-2026? Si lo es, ganarle no significa nada.
  N) VECINDAD. ¿Meseta o pico? Grid de ventana de media movil x objetivo de
     volatilidad.

Correr: .venv/Scripts/python.exe -m afuera.agentes.cripto_mas_trad.ataques2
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
from afuera.agentes.cripto_mas_trad.ataques import (BULLS, rets_de, vara,
                                                    a_igual_riesgo, sin_bulls)

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

TRAD = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]

TRAMOS = [("2014-2016", "2014-01-01", "2016-12-31"),
          ("2017-2019", "2017-01-01", "2019-12-31"),
          ("2020-2021", "2020-01-01", "2021-12-31"),
          ("2022-2026", "2022-01-01", "2026-12-31")]


# ------------------------------------------------------------------ I -------
def bloque_caja_simple(close: pd.DataFrame) -> pd.DataFrame:
    """
    La comparacion honesta contra "no construir nada nuevo".

    Caja A: el 60/40 comprado y rebalanceado.
    Caja B: el trend de cripto que YA corre en el VPS.
    Mezcla: w en la caja B, (1-w) en la caja A, rebalanceada mensualmente.

    Si el mejor punto de esa mezcla iguala al trend multi-activo mezclado, la
    maquinaria conjunta no aporta: alcanza con partir la plata en dos y no
    hablarse entre si.
    """
    cripto = [c for c in close.columns if "-USD" in c]
    cc = close[cripto]
    r_cripto = rets_de(cc, M.trend(cc, 200), vol_target=0.30)
    r_vara = vara(close)
    r_mix = rets_de(close, M.trend(close, 200), vol_target=0.12)
    r_mix100 = rets_de(close, M.trend(close, 100), vol_target=0.12)
    r_ens = rets_de(close, M.ensemble(M.trend(close, 200),
                                      M.momentum_xs(close, 126, 3),
                                      M.risk_parity(close)))
    idx = r_vara.index.intersection(r_cripto.index)
    filas = []
    for w in np.arange(0.0, 0.55, 0.05):
        # rebalanceo mensual entre las dos cajas: se compone dentro del mes
        combo = _mezcla_dos_cajas(r_vara.loc[idx], r_cripto.loc[idx], w)
        filas.append({"caja": f"60/40 + {w:.0%} trend-cripto", "w": round(w, 2),
                      **a_igual_riesgo(combo, r_vara.loc[idx])})
    for nombre, r in (("MIX trend200 vt12", r_mix), ("MIX trend100 vt12", r_mix100),
                      ("MIX ensemble", r_ens)):
        filas.append({"caja": nombre, "w": np.nan,
                      **a_igual_riesgo(r.loc[idx], r_vara.loc[idx])})
    return pd.DataFrame(filas)


def _mezcla_dos_cajas(rA: pd.Series, rB: pd.Series, w: float,
                      cada: int = 21) -> pd.Series:
    """Dos cuentas separadas, rebalanceadas cada `cada` ruedas entre ellas."""
    eqA, eqB = (1 + rA).cumprod(), (1 + rB).cumprod()
    out = np.empty(len(rA))
    a, b = (1 - w), w
    for i in range(len(rA)):
        a *= (1 + rA.iloc[i])
        b *= (1 + rB.iloc[i])
        tot = a + b
        out[i] = tot
        if (i + 1) % cada == 0:
            a, b = tot * (1 - w), tot * w
    s = pd.Series(out, index=rA.index)
    return s.pct_change().fillna(s.iloc[0] - 1.0)


def bloque_caja_simple_tramos(close: pd.DataFrame) -> pd.DataFrame:
    cripto = [c for c in close.columns if "-USD" in c]
    cc = close[cripto]
    r_cripto = rets_de(cc, M.trend(cc, 200), vol_target=0.30)
    r_vara = vara(close)
    cand = {
        "60/40 + 20% trend-cripto": _mezcla_dos_cajas(r_vara, r_cripto, 0.20),
        "60/40 + 30% trend-cripto": _mezcla_dos_cajas(r_vara, r_cripto, 0.30),
        "MIX trend200 vt12": rets_de(close, M.trend(close, 200), vol_target=0.12),
        "MIX trend100 vt12": rets_de(close, M.trend(close, 100), vol_target=0.12),
    }
    filas = []
    for et, ini, fin in TRAMOS + [("sin bulls", None, None), ("TODO", None, None)]:
        if et == "sin bulls":
            v = sin_bulls(r_vara)
            sel = sin_bulls
        elif et == "TODO":
            v = r_vara
            sel = lambda s: s
        else:
            v = r_vara.loc[ini:fin]
            sel = lambda s, i=ini, f=fin: s.loc[i:f]
        if len(v) < 120:
            continue
        filas.append({"tramo": et, "estrategia": "VARA 60/40", "factor": 1.0,
                      **motor.metricas_de_retornos(v)})
        for nombre, r in cand.items():
            filas.append({"tramo": et, "estrategia": nombre,
                          **a_igual_riesgo(sel(r), v)})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ K -------
def bloque_walk_forward(close: pd.DataFrame) -> pd.DataFrame:
    """
    Elegir el parametro con el pasado y medir en el futuro.

    Entrena 3 años, opera 1, avanza 1. En cada corte se elige la combinacion
    (ventana, vol target) con mejor Sharpe en la ventana de entrenamiento y se
    mide su resultado en el año siguiente. Es el ataque que en el patio bajo el
    CAGR de cripto de 32% a 9,7%.
    """
    grid = [(v, vt) for v in (50, 100, 150, 200, 250)
            for vt in (0.08, 0.10, 0.12, 0.15, 0.20)]
    series = {(v, vt): rets_de(close, M.trend(close, v), vol_target=vt)
              for v, vt in grid}
    r_vara = vara(close)
    idx = r_vara.index
    tren, oper = 756, 252
    filas, comp_est, comp_var = [], [], []
    for ini in range(0, len(idx) - tren - oper, oper):
        tr = slice(ini, ini + tren)
        te = slice(ini + tren, ini + tren + oper)
        mejor, mejor_sh = None, -np.inf
        for k, r in series.items():
            s = r.iloc[tr]
            sh = float(s.mean() / s.std() * np.sqrt(252)) if s.std() > 0 else -np.inf
            if sh > mejor_sh:
                mejor, mejor_sh = k, sh
        rt = series[mejor].iloc[te]
        rv = r_vara.iloc[te]
        comp_est.append(float((1 + rt).prod()))
        comp_var.append(float((1 + rv).prod()))
        filas.append({"desde": idx[ini + tren].date(), "elegido": f"MA{mejor[0]} vt{int(mejor[1]*100)}",
                      "ret_estrategia": comp_est[-1] - 1, "ret_6040": comp_var[-1] - 1,
                      "gana": comp_est[-1] > comp_var[-1]})
    d = pd.DataFrame(filas)
    if len(d):
        años = len(d)
        d.attrs["cagr_wf"] = float(np.prod(comp_est) ** (1 / años) - 1)
        d.attrs["cagr_wf_vara"] = float(np.prod(comp_var) ** (1 / años) - 1)
    return d


# ------------------------------------------------------------------ N -------
def bloque_vecindad(close: pd.DataFrame) -> pd.DataFrame:
    r_vara = vara(close)
    filas = []
    for v in (50, 75, 100, 125, 150, 200, 250, 300):
        for vt in (0.08, 0.10, 0.12, 0.15, 0.20, 0.25):
            r = rets_de(close, M.trend(close, v), vol_target=vt)
            m = a_igual_riesgo(r, r_vara)
            m_sb = a_igual_riesgo(sin_bulls(r), sin_bulls(r_vara))
            filas.append({"ventana": v, "vol_target": vt, "cagr_ir": m["cagr"],
                          "sharpe": m["sharpe"], "max_dd": m["max_dd"],
                          "cagr_ir_sin_bulls": m_sb["cagr"],
                          "sharpe_sin_bulls": m_sb["sharpe"]})
    return pd.DataFrame(filas)


# ---------------------------------------------------------------- main -----
def main() -> int:
    close = cargar({t: t for t in ["BTC-USD"] + TRAD})
    r_vara = vara(close)
    m_vara = motor.metricas_de_retornos(r_vara)
    print("=" * 100)
    print(f"  BLOQUE 4 - LOS ATAQUES QUE DECIDEN | BTC + 6 clases | "
          f"{close.index[0].date()} -> {close.index[-1].date()}")
    print(f"  vara 60/40 en este periodo: CAGR {m_vara['cagr']:.2%} | "
          f"Sharpe {m_vara['sharpe']:.2f} | MaxDD {m_vara['max_dd']:.1%}")
    print("=" * 100)

    print("\n  I) CONTRA LA CAJA SIMPLE (60/40 en una cuenta + trend-cripto en otra)")
    i1 = bloque_caja_simple(close)
    i1.to_csv(SALIDA / "ataque_i_caja_simple.csv", index=False)
    v = i1[["caja", "factor", "cagr", "sharpe", "max_dd"]].copy()
    for c in ("cagr", "max_dd"):
        v[c] = (v[c] * 100).round(2)
    print(v.round(2).to_string(index=False))

    print("\n     Lo mismo, tramo por tramo (CAGR % a igual riesgo):")
    i2 = bloque_caja_simple_tramos(close)
    i2.to_csv(SALIDA / "ataque_i_caja_simple_tramos.csv", index=False)
    piv = i2.pivot(index="estrategia", columns="tramo", values="cagr") * 100
    print(piv.round(2).to_string())

    print("\n" + "=" * 100)
    print("  K) WALK-FORWARD DE PARAMETRO (entrena 3 años, opera 1)")
    k = bloque_walk_forward(close)
    k.to_csv(SALIDA / "ataque_k_walkforward.csv", index=False)
    v = k.copy()
    for c in ("ret_estrategia", "ret_6040"):
        v[c] = (v[c] * 100).round(2)
    print(v.to_string(index=False))
    print(f"\n     CAGR compuesto fuera de muestra: {k.attrs['cagr_wf']:.2%}  "
          f"vs 60/40 {k.attrs['cagr_wf_vara']:.2%}  |  "
          f"ventanas ganadas: {k['gana'].mean():.0%} de {len(k)}")

    print("\n" + "=" * 100)
    print("  N) VECINDAD: ¿meseta o pico? (CAGR % a igual riesgo que el 60/40)")
    n = bloque_vecindad(close)
    n.to_csv(SALIDA / "ataque_n_vecindad.csv", index=False)
    piv = n.pivot(index="ventana", columns="vol_target", values="cagr_ir") * 100
    print("     periodo completo:")
    print(piv.round(2).to_string())
    piv2 = n.pivot(index="ventana", columns="vol_target",
                   values="cagr_ir_sin_bulls") * 100
    print(f"\n     sin los bulls (la vara ahi da {motor.metricas_de_retornos(sin_bulls(r_vara))['cagr']:.2%}):")
    print(piv2.round(2).to_string())
    n_gana = int(((n["cagr_ir"] > m_vara["cagr"]) &
                  (n["cagr_ir_sin_bulls"] >
                   motor.metricas_de_retornos(sin_bulls(r_vara))["cagr"])).sum())
    print(f"\n     configuraciones que le ganan al 60/40 en el periodo completo Y "
          f"sin los bulls: {n_gana} de {len(n)}")

    print("\n" + "=" * 100)
    print("  L) ¿ES FLOJA LA VARA EN ESTE PERIODO? 60/40 en distintas ventanas")
    trad_largo = cargar({t: t for t in TRAD})
    for et, cl in (("2006-2026 (20,6a)", trad_largo),
                   ("2014-2026 (11,9a)", trad_largo.loc[close.index[0]:])):
        r = rets_de(cl, M.pesos_fijos(cl, {"SPY": 0.6, "TLT": 0.4}))
        m = motor.metricas_de_retornos(r)
        print(f"     {et}: CAGR {m['cagr']:.2%} | Sharpe {m['sharpe']:.2f} | "
              f"MaxDD {m['max_dd']:.1%} | vol {m['vol']:.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
