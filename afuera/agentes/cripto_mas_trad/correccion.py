"""
Bloque 7 - LA CORRECCION. La sexta aparicion del patron del proyecto.

## Qué estaba mal

Para poder mezclar cripto con ETFs hay que alinear por fecha, y eso deja solo
ruedas habiles. Pero la media movil de 200 se calcula sobre FILAS, no sobre
dias: 200 filas de un calendario de 5 dias son **280 dias de calendario**. La
"caja B" de la mezcla no era el trend de 200 dias que corre en el VPS: era un
trend de 280, mas lento y peor.

Se vio en el bloque 6: la misma estrategia desde 2020-06 da 28,2% con el
calendario de 7 dias y 12,3% con el de 5. No es ruido, es otra estrategia.

Es la sexta vez que aparece el mismo patron en este proyecto (el SL del
min_hold, el funding predicho, los SHORTs fantasma, el universo del carry, el
vol targeting que cancelaba el apalancamiento): *la herramienta mide algo
distinto de lo que dice medir*.

## Cómo se corrige

La caja B se calcula sobre la serie completa de cripto (7 dias, media de 200
dias reales, anualizando con 365) y RECIEN DESPUES se lee su valor en las
ruedas habiles. Eso es literalmente lo que pasaria en la realidad: el bot de
cripto decide todos los dias, incluido el sabado; la cuenta de ETFs solo se
puede tocar de lunes a viernes. Muestrear la curva de capital no pierde nada:
el producto de los cocientes telescopea, asi que el retorno total es identico.

Para el trend multi-activo mezclado (MIX) no hay arreglo posible —ahi cripto y
ETFs TIENEN que compartir filas—, asi que se reporta con la ventana equivalente
(143 filas habiles = 200 dias de calendario) al lado de la de 200 filas.

Correr: .venv/Scripts/python.exe -m afuera.agentes.cripto_mas_trad.correccion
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
from afuera.agentes.cripto_mas_trad.ataques3 import mezcla_dos_cajas

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

TRAD = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]
TRAMOS = [("2014-2016", "2014-01-01", "2016-12-31"),
          ("2017-2019", "2017-01-01", "2019-12-31"),
          ("2020-2021", "2020-01-01", "2021-12-31"),
          ("2022-2026", "2022-01-01", "2026-12-31")]


def caja_cripto(tickers: list[str], indice: pd.DatetimeIndex,
                ventana: int = 200, vt: float = 0.30,
                lastre: float = 0.0) -> pd.Series:
    """
    El trend de cripto TAL COMO CORRE: calendario de 7 dias, media de 200 dias
    reales, vol targeting anualizado con 365. Despues se lee en ruedas habiles.
    """
    px = cargar({t: t for t in tickers})
    if lastre:
        t = np.arange(len(px))
        px = px.mul(np.exp(np.log(1 - lastre) * t / 365), axis=0)
    curva, _ = motor.simular(px, M.trend(px, ventana), vol_target=vt,
                             trading_days=365, costos=motor.COSTO_CRIPTO)
    c = curva.reindex(indice.union(curva.index)).ffill().reindex(indice)
    r = c.pct_change()
    r.iloc[0] = 0.0
    return r.dropna()


def tabla(close: pd.DataFrame, rc: pd.Series, etiqueta: str,
          extra: dict | None = None) -> pd.DataFrame:
    rv = vara(close)
    idx = rv.index.intersection(rc.index)
    rv, rc = rv.loc[idx], rc.loc[idx]
    cand = {f"60/40 + {int(w*100)}% trend-cripto": mezcla_dos_cajas(rv, rc, w)
            for w in (0.10, 0.20, 0.30, 0.40)}
    cand["solo trend-cripto"] = rc
    for k, v in (extra or {}).items():
        cand[k] = v.loc[idx]
    filas = []
    for et, ini, fin in TRAMOS + [("sin bulls", None, None), ("TODO", None, None)]:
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


def wf_reparto(rv: pd.Series, rc: pd.Series) -> pd.DataFrame:
    ws = np.round(np.arange(0.0, 1.01, 0.05), 2)
    series = {w: mezcla_dos_cajas(rv, rc, w) for w in ws}
    tren, oper = 756, 252
    filas, ce, cv = [], [], []
    for ini in range(0, len(rv) - tren - oper, oper):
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
        filas.append({"desde": rv.index[ini + tren].date(), "w_elegido": mejor,
                      "ret_mezcla": ce[-1] - 1, "ret_6040": cv[-1] - 1,
                      "gana": ce[-1] > cv[-1]})
    d = pd.DataFrame(filas)
    d.attrs["cagr"] = float(np.prod(ce) ** (1 / len(d)) - 1)
    d.attrs["cagr_vara"] = float(np.prod(cv) ** (1 / len(d)) - 1)
    return d


def main() -> int:
    close = cargar({t: t for t in ["BTC-USD"] + TRAD})
    close_eth = cargar({t: t for t in ["BTC-USD", "ETH-USD"] + TRAD})

    print("=" * 100)
    print("  BLOQUE 7 - CORRECCION: la caja de cripto ahora es la que corre de verdad")
    print("=" * 100)

    # --- cuanto cambia -----------------------------------------------------
    print("\n  0) EL TAMAÑO DEL ERROR (trend de cripto, mismo periodo)")
    for tk, et in ((["BTC-USD"], "BTC"), (["BTC-USD", "ETH-USD"], "BTC+ETH")):
        idx = close.index if et == "BTC" else close_eth.index
        malo_px = (close if et == "BTC" else close_eth)[tk]
        malo, _ = motor.simular(malo_px, M.trend(malo_px, 200), vol_target=0.30,
                                costos=motor.COSTO_CRIPTO)
        m_malo = motor.metricas(malo)
        r_bien = caja_cripto(tk, idx)
        m_bien = motor.metricas_de_retornos(r_bien)
        print(f"     {et:8s} 200 filas habiles (=280 dias): CAGR {m_malo['cagr']:6.1%} "
              f"Sharpe {m_malo['sharpe']:.2f} MaxDD {m_malo['max_dd']:6.1%}")
        print(f"     {et:8s} 200 dias reales (lo que corre): CAGR {m_bien['cagr']:6.1%} "
              f"Sharpe {m_bien['sharpe']:.2f} MaxDD {m_bien['max_dd']:6.1%}")

    # --- tabla principal corregida ----------------------------------------
    print("\n" + "=" * 100)
    print("  1) TRAMO POR TRAMO CON LA CAJA CORREGIDA (CAGR % a igual riesgo)")
    print("=" * 100)
    extra_btc = {
        "MIX trend143 vt12": rets_de(close, M.trend(close, 143), vol_target=0.12),
        "MIX trend200 vt12": rets_de(close, M.trend(close, 200), vol_target=0.12),
    }
    extra_eth = {
        "MIX trend143 vt12": rets_de(close_eth, M.trend(close_eth, 143), vol_target=0.12),
        "MIX trend200 vt12": rets_de(close_eth, M.trend(close_eth, 200), vol_target=0.12),
    }
    t1 = tabla(close, caja_cripto(["BTC-USD"], close.index), "BTC (11,9a)", extra_btc)
    t2 = tabla(close_eth, caja_cripto(["BTC-USD", "ETH-USD"], close_eth.index),
               "BTC+ETH (8,8a)", extra_eth)
    todo = pd.concat([t1, t2])
    todo.to_csv(SALIDA / "corr_1_tramos.csv", index=False)
    for u in todo["universo"].unique():
        d = todo[todo.universo == u]
        piv = d.pivot(index="estrategia", columns="tramo", values="cagr") * 100
        pivs = d.pivot(index="estrategia", columns="tramo", values="sharpe")
        print(f"\n     {u}   CAGR % a igual riesgo:")
        print(piv.round(2).to_string())
        v = piv["TODO"].copy()
        gana_todo = [e for e in piv.index if e != "VARA 60/40"
                     and all(piv.loc[e, c] > piv.loc["VARA 60/40", c]
                             for c in piv.columns)]
        print(f"     >>> le ganan al 60/40 en TODOS los tramos: "
              + (", ".join(gana_todo) if gana_todo else "NINGUNA"))

    # --- walk forward corregido -------------------------------------------
    print("\n" + "=" * 100)
    print("  2) WALK-FORWARD DEL REPARTO (grid abierto 0-100%)")
    print("=" * 100)
    rv = vara(close)
    rc = caja_cripto(["BTC-USD"], close.index)
    idx = rv.index.intersection(rc.index)
    wf = wf_reparto(rv.loc[idx], rc.loc[idx])
    wf.to_csv(SALIDA / "corr_2_wf.csv", index=False)
    v = wf.copy()
    for c in ("ret_mezcla", "ret_6040"):
        v[c] = (v[c] * 100).round(2)
    print(v.to_string(index=False))
    print(f"\n     CAGR fuera de muestra {wf.attrs['cagr']:.2%} vs 60/40 "
          f"{wf.attrs['cagr_vara']:.2%} | gana {wf['gana'].mean():.0%} de {len(wf)}")
    print(f"     w elegido por año: {list(wf['w_elegido'])}")

    # --- curva de w --------------------------------------------------------
    print("\n" + "=" * 100)
    print("  3) LA CURVA DE w CON LA CAJA CORREGIDA")
    print("=" * 100)
    filas = []
    for w in np.round(np.arange(0.0, 1.01, 0.05), 2):
        r = mezcla_dos_cajas(rv.loc[idx], rc.loc[idx], w)
        m = a_igual_riesgo(r, rv.loc[idx])
        m_sb = a_igual_riesgo(sin_bulls(r), sin_bulls(rv.loc[idx]))
        m22 = a_igual_riesgo(r.loc["2022":], rv.loc[idx].loc["2022":])
        filas.append({"w": w, "cagr_ir": m["cagr"], "sharpe": m["sharpe"],
                      "max_dd": m["max_dd"], "vol_natural": m["vol"] / m["factor"],
                      "cagr_sin_bulls": m_sb["cagr"], "cagr_2022_26": m22["cagr"]})
    cw = pd.DataFrame(filas)
    cw.to_csv(SALIDA / "corr_3_curva_w.csv", index=False)
    v = cw.copy()
    for c in v.columns[1:]:
        if c != "sharpe":
            v[c] = (v[c] * 100).round(2)
    print(v.round(2).to_string(index=False))
    print(f"     maximos: TODO w={cw.loc[cw.cagr_ir.idxmax(),'w']:.0%} | "
          f"sin bulls w={cw.loc[cw.cagr_sin_bulls.idxmax(),'w']:.0%} | "
          f"2022-26 w={cw.loc[cw.cagr_2022_26.idxmax(),'w']:.0%}")

    # --- escenarios --------------------------------------------------------
    print("\n" + "=" * 100)
    print("  4) ESCENARIOS DE CRIPTO CON LA CAJA CORREGIDA")
    print("=" * 100)
    años = len(close) / 252
    cagr_btc = (close["BTC-USD"].iloc[-1] / close["BTC-USD"].iloc[0]) ** (1 / años) - 1
    cagr_spy = (close["SPY"].iloc[-1] / close["SPY"].iloc[0]) ** (1 / años) - 1
    print(f"     BTC {cagr_btc:.1%} anual | SPY {cagr_spy:.1%} anual en el periodo")
    esc = {"tal cual paso": 0.0,
           "BTC rinde como SPY": 1 - (1 + cagr_spy) / (1 + cagr_btc),
           "BTC rinde 0%/año": 1 - 1 / (1 + cagr_btc),
           "BTC rinde -10%/año": 1 - 0.90 / (1 + cagr_btc),
           "BTC rinde -20%/año": 1 - 0.80 / (1 + cagr_btc)}
    filas = []
    for et, lastre in esc.items():
        rc_l = caja_cripto(["BTC-USD"], close.index, lastre=lastre)
        cl = aplicar_lastre(close, lastre)
        rv_l = vara(cl)
        i2 = rv_l.index.intersection(rc_l.index)
        m_v = motor.metricas_de_retornos(rv_l.loc[i2])
        fila = {"escenario": et}
        for w in (0.20, 0.30, 0.40):
            m = a_igual_riesgo(mezcla_dos_cajas(rv_l.loc[i2], rc_l.loc[i2], w),
                               rv_l.loc[i2])
            fila[f"w={int(w*100)}%"] = (m["cagr"] - m_v["cagr"]) * 100
        m_p = a_igual_riesgo(rets_de(cl, M.pesos_fijos(
            cl, {"SPY": 0.54, "TLT": 0.36, "BTC-USD": 0.10}), rebalance=21).loc[i2],
            rv_l.loc[i2])
        fila["10% BTC comprado"] = (m_p["cagr"] - m_v["cagr"]) * 100
        filas.append(fila)
    e = pd.DataFrame(filas)
    e.to_csv(SALIDA / "corr_4_escenarios.csv", index=False)
    print("\n     ventaja sobre el 60/40 en puntos de CAGR (a igual riesgo):")
    print(e.round(2).to_string(index=False))

    # --- ruina -------------------------------------------------------------
    print("\n" + "=" * 100)
    print("  5) BOOTSTRAP (5.000 años sinteticos por bloques)")
    print("=" * 100)
    for w in (0.0, 0.20, 0.30, 0.40):
        r = mezcla_dos_cajas(rv.loc[idx], rc.loc[idx], w) if w else rv.loc[idx]
        r2, f = motor.escalar_a_vol(r, float(rv.loc[idx].std() * np.sqrt(252)))
        b = lab.bootstrap((1 + r2).cumprod())
        print(f"     w={w:.0%} (factor {f:.2f}): P(perder la mitad)={b['p_ruina50']:.2%} | "
              f"P(año negativo)={b['p_year_neg']:.1%} | caida P90={b['dd_p90']:.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
