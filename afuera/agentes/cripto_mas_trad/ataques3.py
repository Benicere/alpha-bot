"""
Bloque 5 - Cerrar el resultado del bloque 4.

El bloque 4 mostro que la construccion GANADORA no es el trend multi-activo
sobre el universo mezclado, sino la mas tonta posible: 60/40 en una cuenta y el
trend de cripto que ya corre en el VPS en otra, rebalanceando entre las dos.
Eso obliga a cuatro cosas antes de escribirlo:

  1. Cobrarle el costo de rebalancear entre cajas (el bloque 4 no lo cobraba).
  2. Walk-forward del reparto w: elegirlo con el pasado y medirlo en el futuro.
  3. Repetir todo en el universo con ETH (el que el bot ya opera).
  4. Poner en numeros de cuanto depende el resultado de que BTC repita: el
     escenario "BTC rinde como el S&P de aca en adelante".

Correr: .venv/Scripts/python.exe -m afuera.agentes.cripto_mas_trad.ataques3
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
from afuera import mecanicas as M
from afuera.datos import cargar
from afuera.agentes.cripto_mas_trad import motor
from afuera.agentes.cripto_mas_trad.ataques import (rets_de, vara, a_igual_riesgo,
                                                    sin_bulls, aplicar_lastre)

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

TRAD = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]
TRAMOS = [("2014-2016", "2014-01-01", "2016-12-31"),
          ("2017-2019", "2017-01-01", "2019-12-31"),
          ("2020-2021", "2020-01-01", "2021-12-31"),
          ("2022-2026", "2022-01-01", "2026-12-31")]

# Costo de mover plata entre las dos cuentas. Se cobra el de cripto (0,07%),
# porque la pata que se mueve es la que entra o sale del trend de cripto.
COSTO_ENTRE_CAJAS = motor.COSTO_CRIPTO


def mezcla_dos_cajas(rA: pd.Series, rB: pd.Series, w: float, cada: int = 21,
                     cobrar: bool = True) -> pd.Series:
    """
    Dos cuentas separadas, rebalanceadas cada `cada` ruedas.

    A diferencia del bloque 4, aca SI se cobra el costo de mover el dinero de
    una cuenta a la otra. Es el mismo patron del proyecto: si la herramienta no
    cobra lo que la operacion cuesta, mide algo distinto de lo que dice medir.
    """
    out = np.empty(len(rA))
    a, b = (1 - w), w
    for i in range(len(rA)):
        a *= (1 + rA.iloc[i])
        b *= (1 + rB.iloc[i])
        tot = a + b
        if (i + 1) % cada == 0 and tot > 0:
            objetivo_b = tot * w
            movido = abs(objetivo_b - b)
            if cobrar:
                tot -= movido * COSTO_ENTRE_CAJAS
            a, b = tot * (1 - w), tot * w
        out[i] = tot
    s = pd.Series(out, index=rA.index)
    r = s.pct_change()
    r.iloc[0] = s.iloc[0] - 1.0
    return r


def cajas(close: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    cripto = [c for c in close.columns if "-USD" in c]
    cc = close[cripto]
    return vara(close), rets_de(cc, M.trend(cc, 200), vol_target=0.30)


# ------------------------------------------------------------------- 1 ------
def bloque_costo_de_rebalanceo(close: pd.DataFrame) -> pd.DataFrame:
    rv, rc = cajas(close)
    filas = []
    for w in (0.10, 0.20, 0.30, 0.40):
        for cada, et in ((21, "mensual"), (63, "trimestral"), (252, "anual")):
            for cobrar in (True, False):
                r = mezcla_dos_cajas(rv, rc, w, cada, cobrar)
                m = a_igual_riesgo(r, rv)
                filas.append({"w_cripto": w, "rebalanceo": et, "cobra_costo": cobrar,
                              "cagr_ir": m["cagr"], "sharpe": m["sharpe"],
                              "max_dd": m["max_dd"]})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------- 2 ------
def bloque_wf_reparto(close: pd.DataFrame) -> pd.DataFrame:
    """
    Elegir w con el pasado y medirlo en el futuro. Entrena 3 años, opera 1.

    Se elige el w con mejor Sharpe en el entrenamiento, entre 0 y 50%. Si el w
    elegido salta de un extremo al otro cada año, el 'optimo' del periodo
    completo es una ilusion de mirar el resultado.
    """
    rv, rc = cajas(close)
    ws = np.round(np.arange(0.0, 0.55, 0.05), 2)
    series = {w: mezcla_dos_cajas(rv, rc, w) for w in ws}
    idx = rv.index
    tren, oper = 756, 252
    filas, ce, cv = [], [], []
    for ini in range(0, len(idx) - tren - oper, oper):
        tr, te = slice(ini, ini + tren), slice(ini + tren, ini + tren + oper)
        mejor, mejor_sh = None, -np.inf
        for w, r in series.items():
            s = r.iloc[tr]
            sh = float(s.mean() / s.std() * np.sqrt(252)) if s.std() > 0 else -np.inf
            if sh > mejor_sh:
                mejor, mejor_sh = w, sh
        rt, rvt = series[mejor].iloc[te], rv.iloc[te]
        ce.append(float((1 + rt).prod()))
        cv.append(float((1 + rvt).prod()))
        filas.append({"desde": idx[ini + tren].date(), "w_elegido": mejor,
                      "ret_mezcla": ce[-1] - 1, "ret_6040": cv[-1] - 1,
                      "gana": ce[-1] > cv[-1]})
    d = pd.DataFrame(filas)
    if len(d):
        d.attrs["cagr"] = float(np.prod(ce) ** (1 / len(d)) - 1)
        d.attrs["cagr_vara"] = float(np.prod(cv) ** (1 / len(d)) - 1)
    return d


# ------------------------------------------------------------------- 3 ------
def bloque_tramos_caja(close: pd.DataFrame, etiqueta: str) -> pd.DataFrame:
    rv, rc = cajas(close)
    cand = {f"60/40 + {int(w*100)}% trend-cripto": mezcla_dos_cajas(rv, rc, w)
            for w in (0.10, 0.20, 0.30)}
    cand["MIX trend100 vt12"] = rets_de(close, M.trend(close, 100), vol_target=0.12)
    cand["MIX trend200 vt12"] = rets_de(close, M.trend(close, 200), vol_target=0.12)
    cand["solo trend-cripto"] = rc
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
        if len(v) < 120:
            continue
        filas.append({"universo": etiqueta, "tramo": et, "estrategia": "VARA 60/40",
                      "factor": 1.0, **motor.metricas_de_retornos(v)})
        for nombre, r in cand.items():
            filas.append({"universo": etiqueta, "tramo": et, "estrategia": nombre,
                          **a_igual_riesgo(sel(r), v)})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------- 4 ------
def bloque_escenario_btc(close: pd.DataFrame) -> pd.DataFrame:
    """
    El escenario que decide si esto es una estrategia o una apuesta a BTC.

    Se le aplica a cripto un lastre igual a (CAGR de cripto - CAGR objetivo),
    ANTES de calcular las señales, y se mide que queda. El caso interesante es
    'cripto rinde como el S&P': si con eso la ventaja sigue, hay mecanica; si
    se evapora, era exposicion a un activo en un rally historico.
    """
    cripto = [c for c in close.columns if "-USD" in c]
    años = len(close) / 252
    cagr_btc = (close["BTC-USD"].iloc[-1] / close["BTC-USD"].iloc[0]) ** (1 / años) - 1
    cagr_spy = (close["SPY"].iloc[-1] / close["SPY"].iloc[0]) ** (1 / años) - 1
    escenarios = {
        "tal cual paso": 0.0,
        "cripto -10 pp/año": 0.10,
        "cripto -20 pp/año": 0.20,
        "cripto rinde como SPY": 1 - (1 + cagr_spy) / (1 + cagr_btc),
        "cripto rinde 0%/año": 1 - 1 / (1 + cagr_btc),
        "cripto rinde -10%/año": 1 - 0.90 / (1 + cagr_btc),
    }
    filas = []
    for et, lastre in escenarios.items():
        cl = aplicar_lastre(close, lastre)
        rv, rc = cajas(cl)
        m_v = motor.metricas_de_retornos(rv)
        cagr_btc_esc = (cl["BTC-USD"].iloc[-1] / cl["BTC-USD"].iloc[0]) ** (1 / años) - 1
        for nombre, r in {"60/40 + 20% trend-cripto": mezcla_dos_cajas(rv, rc, 0.20),
                          "60/40 + 30% trend-cripto": mezcla_dos_cajas(rv, rc, 0.30),
                          "MIX trend100 vt12": rets_de(cl, M.trend(cl, 100),
                                                       vol_target=0.12),
                          "60/40 + 10% BTC comprado": rets_de(
                              cl, M.pesos_fijos(cl, {"SPY": 0.54, "TLT": 0.36,
                                                     "BTC-USD": 0.10}),
                              rebalance=21)}.items():
            m = a_igual_riesgo(r, rv)
            filas.append({"escenario": et, "lastre": round(lastre, 3),
                          "cagr_btc_resultante": cagr_btc_esc,
                          "estrategia": nombre, "cagr_ir": m["cagr"],
                          "sharpe": m["sharpe"], "vs_6040_pp": (m["cagr"] - m_v["cagr"]) * 100})
    d = pd.DataFrame(filas)
    d.attrs["cagr_btc"] = cagr_btc
    d.attrs["cagr_spy"] = cagr_spy
    return d


# ---------------------------------------------------------------- main -----
def main() -> int:
    close = cargar({t: t for t in ["BTC-USD"] + TRAD})
    close_eth = cargar({t: t for t in ["BTC-USD", "ETH-USD"] + TRAD})
    print("=" * 100)
    print("  BLOQUE 5 - CERRAR EL RESULTADO")
    print("=" * 100)

    print("\n  1) COSTO DE REBALANCEAR ENTRE LAS DOS CAJAS (CAGR % a igual riesgo)")
    b1 = bloque_costo_de_rebalanceo(close)
    b1.to_csv(SALIDA / "cierre_1_costo_rebalanceo.csv", index=False)
    piv = b1.pivot_table(index=["w_cripto", "rebalanceo"], columns="cobra_costo",
                         values="cagr_ir") * 100
    piv.columns = ["sin cobrar", "cobrando"]
    piv["diferencia_pp"] = piv["cobrando"] - piv["sin cobrar"]
    print(piv.round(3).to_string())

    print("\n" + "=" * 100)
    print("  2) WALK-FORWARD DEL REPARTO w (elegido con el pasado)")
    b2 = bloque_wf_reparto(close)
    b2.to_csv(SALIDA / "cierre_2_wf_reparto.csv", index=False)
    v = b2.copy()
    for c in ("ret_mezcla", "ret_6040"):
        v[c] = (v[c] * 100).round(2)
    print(v.to_string(index=False))
    print(f"\n     CAGR fuera de muestra: {b2.attrs['cagr']:.2%} vs 60/40 "
          f"{b2.attrs['cagr_vara']:.2%} | ventanas ganadas {b2['gana'].mean():.0%} "
          f"de {len(b2)}")
    print(f"     w elegido: {sorted(b2['w_elegido'].unique())} -> "
          f"{'SALTA' if b2['w_elegido'].nunique() > 3 else 'estable'}")

    print("\n" + "=" * 100)
    print("  3) TRAMO POR TRAMO, LOS DOS UNIVERSOS (CAGR % a igual riesgo)")
    b3 = pd.concat([bloque_tramos_caja(close, "BTC (11,9a)"),
                    bloque_tramos_caja(close_eth, "BTC+ETH (8,8a)")])
    b3.to_csv(SALIDA / "cierre_3_tramos.csv", index=False)
    for u in b3["universo"].unique():
        d = b3[b3.universo == u]
        piv = d.pivot(index="estrategia", columns="tramo", values="cagr") * 100
        print(f"\n     {u}:")
        print(piv.round(2).to_string())

    print("\n" + "=" * 100)
    print("  4) ESCENARIOS DE BTC (¿mecanica o apuesta al activo?)")
    b4 = bloque_escenario_btc(close)
    b4.to_csv(SALIDA / "cierre_4_escenarios.csv", index=False)
    print(f"     en el periodo medido: BTC {b4.attrs['cagr_btc']:.1%} anual, "
          f"SPY {b4.attrs['cagr_spy']:.1%} anual")
    piv = b4.pivot_table(index=["escenario", "cagr_btc_resultante"],
                         columns="estrategia", values="vs_6040_pp")
    print("\n     ventaja sobre el 60/40 en puntos de CAGR (a igual riesgo):")
    print(piv.round(2).to_string())

    print("\n" + "=" * 100)
    print("  5) BOOTSTRAP DE LA MEZCLA GANADORA")
    rv, rc = cajas(close)
    for w in (0.0, 0.20, 0.30):
        r = mezcla_dos_cajas(rv, rc, w) if w else rv
        r2, f = motor.escalar_a_vol(r, float(rv.std() * np.sqrt(252)))
        b = lab.bootstrap((1 + r2).cumprod())
        print(f"     w={w:.0%}: P(perder la mitad)={b['p_ruina50']:.2%} | "
              f"P(año negativo)={b['p_year_neg']:.1%} | "
              f"caida P90={b['dd_p90']:.1%} | ret P5={b['ret_p5']:.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
