"""
Bloque 3 - Los ataques. Donde se le busca la falla al resultado del bloque 2.

El bloque 2 dio, por primera vez en ~1.600 corridas del proyecto, un puñado de
cosas que le ganan al 60/40 a igual riesgo en AMBAS mitades. Eso obliga a
sospechar, no a festejar: el periodo de BTC (2014-2026) es el mayor bull de la
historia de su clase de activo. Cualquier cosa que lo contenga se ve bien.

Los ataques:

  A) El porcentaje optimo de BTC en el 60/40, y si ese optimo se queda quieto
     entre periodos. Si salta de lugar, es el patron "salto de zona" que ya mato
     a EXP-01 y al lado SHORT.
  B) Frecuencia de rebalanceo.
  C) EXCLUYENDO los dos bulls extremos (2017 y 2020-2021). Se empalman los
     retornos de los tramos que quedan.
  D) Por sub-periodo de calendario, incluido 2022-2026 (post-bull) por separado.
  E) Retornos año por año.
  F) EL ATAQUE QUE DECIDE: cuanto tiene que rendir BTC de menos para que la
     ventaja desaparezca. Se le aplica un lastre anual al precio de BTC/ETH
     ANTES de calcular las señales, y se busca el punto de empate con el 60/40.
     Es la pregunta que de verdad importa: no "¿funciono?" sino "¿cuanto del
     resultado es apuesta a que BTC repita?".
  G) Bootstrap de ruina + ventanas rodantes de 3 años sobre la VENTAJA (no
     sobre el retorno absoluto: ese es el error que el propio REGISTRO.md dejo
     anotado como hueco del pre-registro anterior).
  H) Costos al triple.

Correr: .venv/Scripts/python.exe -m afuera.agentes.cripto_mas_trad.ataques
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

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

TRAD = ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"]
CRIPTO = ["BTC-USD", "ETH-USD"]


def rets_de(close, tw, **kw) -> pd.Series:
    curva, _ = motor.simular(close, tw, **kw)
    return curva.pct_change().dropna()


def vara(close: pd.DataFrame, **kw) -> pd.Series:
    return rets_de(close, M.pesos_fijos(close, {"SPY": 0.6, "TLT": 0.4}), **kw)


def a_igual_riesgo(r: pd.Series, r_vara: pd.Series) -> dict:
    vol_obj = float(r_vara.std() * np.sqrt(motor.TRADING_DAYS))
    r2, f = motor.escalar_a_vol(r, vol_obj)
    m = motor.metricas_de_retornos(r2)
    m["factor"] = round(f, 2)
    return m


def candidatos(close: pd.DataFrame) -> dict:
    cripto = [c for c in close.columns if "-USD" in c]
    trad = [c for c in close.columns if "-USD" not in c]
    cc, ct = close[cripto], close[trad]
    d = {
        "MIX trend200 vt12": rets_de(close, M.trend(close, 200), vol_target=0.12),
        "MIX trend100 vt12": rets_de(close, M.trend(close, 100), vol_target=0.12),
        "MIX ensemble": rets_de(close, M.ensemble(
            M.trend(close, 200), M.momentum_xs(close, 126, 3), M.risk_parity(close))),
        "MIX riskparity": rets_de(close, M.risk_parity(close)),
        "CRIPTO trend200 vt30": rets_de(cc, M.trend(cc, 200), vol_target=0.30),
        "TRAD trend200": rets_de(ct, M.trend(ct, 200)),
        "TRAD momXS 6m k2": rets_de(ct, M.momentum_xs(ct, 126, 2)),
        "60/40 + 5% BTC": rets_de(close, M.pesos_fijos(
            close, {"SPY": 0.57, "TLT": 0.38, "BTC-USD": 0.05}), rebalance=21),
        "60/40 + 10% BTC": rets_de(close, M.pesos_fijos(
            close, {"SPY": 0.54, "TLT": 0.36, "BTC-USD": 0.10}), rebalance=21),
        "hold BTC": close["BTC-USD"].pct_change().dropna(),
    }
    return d


# ------------------------------------------------------------------ A -------
def bloque_pct_optimo(close: pd.DataFrame) -> pd.DataFrame:
    """
    El grid de asignacion fija. Se mide en el periodo entero y en cada tramo,
    y se busca donde cae el maximo. Un optimo que salta de lugar entre periodos
    no es un parametro: es ruido con nombre.
    """
    tramos = {"TODO": (close.index[0], close.index[-1]),
              "2014-2019": ("2014-01-01", "2019-12-31"),
              "2020-2021": ("2020-01-01", "2021-12-31"),
              "2022-2026": ("2022-01-01", "2026-12-31")}
    filas = []
    r_vara_full = vara(close)
    series = {}
    for x in np.arange(0.0, 0.26, 0.01):
        w = {"SPY": 0.6 * (1 - x), "TLT": 0.4 * (1 - x), "BTC-USD": x}
        series[round(x, 2)] = rets_de(close, M.pesos_fijos(close, w), rebalance=21)
    for et, (ini, fin) in tramos.items():
        v = r_vara_full.loc[ini:fin]
        if len(v) < 120:
            continue
        for x, r in series.items():
            m = a_igual_riesgo(r.loc[ini:fin], v)
            filas.append({"tramo": et, "pct_btc": x, "cagr_ir": m["cagr"],
                          "sharpe": m["sharpe"], "max_dd": m["max_dd"],
                          "vol_sin_escalar": float(r.loc[ini:fin].std()
                                                   * np.sqrt(motor.TRADING_DAYS))})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ B -------
def bloque_rebalanceo(close: pd.DataFrame) -> pd.DataFrame:
    filas = []
    combos = {
        "60/40 + 5% BTC": M.pesos_fijos(close, {"SPY": 0.57, "TLT": 0.38,
                                                "BTC-USD": 0.05}),
        "60/40 + 10% BTC": M.pesos_fijos(close, {"SPY": 0.54, "TLT": 0.36,
                                                 "BTC-USD": 0.10}),
        "60/40 puro": M.pesos_fijos(close, {"SPY": 0.6, "TLT": 0.4}),
        "MIX trend200 vt12": M.trend(close, 200),
    }
    for nombre, tw in combos.items():
        kw = {"vol_target": 0.12} if "vt12" in nombre else {}
        for reb, et in ((1, "diario"), (5, "semanal"), (21, "mensual"),
                        (63, "trimestral"), (252, "anual")):
            curva, st = motor.simular(close, tw, rebalance=reb, **kw)
            m = motor.metricas(curva)
            filas.append({"estrategia": nombre, "rebalanceo": et, "dias": reb,
                          "turnover_anual": st["turnover"] / (len(close) / 252),
                          **m})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ C -------
BULLS = [("2017-01-01", "2017-12-31"), ("2020-01-01", "2021-12-31")]


def sin_bulls(r: pd.Series) -> pd.Series:
    """Saca los dos bulls extremos y empalma lo que queda."""
    mask = pd.Series(True, index=r.index)
    for ini, fin in BULLS:
        mask &= ~((r.index >= ini) & (r.index <= fin))
    return r[mask]


def bloque_sin_bulls(close: pd.DataFrame) -> pd.DataFrame:
    v = sin_bulls(vara(close))
    filas = [{"estrategia": "VARA 60/40", "factor": 1.0,
              **motor.metricas_de_retornos(v)}]
    for nombre, r in candidatos(close).items():
        m = a_igual_riesgo(sin_bulls(r), v)
        filas.append({"estrategia": nombre, **m})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ D -------
def bloque_subperiodos(close: pd.DataFrame) -> pd.DataFrame:
    tramos = [("2014-2016", "2014-01-01", "2016-12-31"),
              ("2017-2019", "2017-01-01", "2019-12-31"),
              ("2020-2021", "2020-01-01", "2021-12-31"),
              ("2022-2026", "2022-01-01", "2026-12-31")]
    rv = vara(close)
    cand = candidatos(close)
    filas = []
    for et, ini, fin in tramos:
        v = rv.loc[ini:fin]
        if len(v) < 120:
            continue
        filas.append({"tramo": et, "estrategia": "VARA 60/40", "factor": 1.0,
                      **motor.metricas_de_retornos(v)})
        for nombre, r in cand.items():
            filas.append({"tramo": et, "estrategia": nombre,
                          **a_igual_riesgo(r.loc[ini:fin], v)})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ E -------
def bloque_anual(close: pd.DataFrame) -> pd.DataFrame:
    cand = {"VARA 60/40": vara(close), **candidatos(close)}
    out = {}
    for nombre, r in cand.items():
        out[nombre] = r.groupby(r.index.year).apply(lambda s: (1 + s).prod() - 1)
    return pd.DataFrame(out)


# ------------------------------------------------------------------ F -------
def aplicar_lastre(close: pd.DataFrame, lastre_anual: float) -> pd.DataFrame:
    """
    Le resta `lastre_anual` de rendimiento compuesto al precio de cripto, ANTES
    de calcular cualquier señal. No es lo mismo que restarlo al final: cambia
    la serie de precios, y por lo tanto cambia cuando el trend compra y vende.
    """
    out = close.copy()
    t = np.arange(len(close))
    factor = np.exp(np.log(1 - lastre_anual) * t / motor.TRADING_DAYS)
    for c in close.columns:
        if "-USD" in c:
            out[c] = close[c].values * factor
    return out


def bloque_lastre(close: pd.DataFrame) -> pd.DataFrame:
    """Cuanto tiene que rendir cripto de MENOS para que la ventaja se evapore."""
    filas = []
    for lastre in (0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40):
        cl = aplicar_lastre(close, lastre)
        v = vara(cl)                       # la vara no tiene cripto: no cambia
        m_v = motor.metricas_de_retornos(v)
        for nombre, r in candidatos(cl).items():
            m = a_igual_riesgo(r, v)
            filas.append({"lastre_btc_anual": lastre, "estrategia": nombre,
                          "cagr_ir": m["cagr"], "sharpe": m["sharpe"],
                          "vs_6040_pp": (m["cagr"] - m_v["cagr"]) * 100,
                          "cagr_6040": m_v["cagr"]})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ G -------
def bloque_ruina_y_ventanas(close: pd.DataFrame) -> pd.DataFrame:
    rv = vara(close)
    vol_obj = float(rv.std() * np.sqrt(motor.TRADING_DAYS))
    filas = []
    for nombre, r in {"VARA 60/40": rv, **candidatos(close)}.items():
        r2, f = motor.escalar_a_vol(r, vol_obj)
        curva = (1 + r2).cumprod()
        b = lab.bootstrap(curva)
        # ventanas rodantes de 3 años sobre la VENTAJA contra la vara
        exc = (r2 - rv).rolling(756).apply(lambda s: (1 + s).prod() - 1, raw=False)
        # aproximacion: diferencia de compuestos en ventanas de 756 ruedas
        w_est, w_var = [], []
        for i in range(0, len(r2) - 756, 63):
            w_est.append((1 + r2.iloc[i:i + 756]).prod())
            w_var.append((1 + rv.iloc[i:i + 756]).prod())
        w_est, w_var = np.array(w_est), np.array(w_var)
        gana = float((w_est > w_var).mean()) if len(w_est) else np.nan
        filas.append({"estrategia": nombre, "factor": round(f, 2),
                      "p_ruina50": b.get("p_ruina50"), "p_año_neg": b.get("p_year_neg"),
                      "dd_p90": b.get("dd_p90"), "ret_p5": b.get("ret_p5"),
                      "vent3a_gana_al_6040": gana, "n_ventanas": len(w_est)})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ H -------
def bloque_costos(close: pd.DataFrame) -> pd.DataFrame:
    cripto = [c for c in close.columns if "-USD" in c]
    trad = [c for c in close.columns if "-USD" not in c]
    defs = {
        "MIX trend200 vt12": (close, M.trend(close, 200), {"vol_target": 0.12}),
        "MIX ensemble": (close, M.ensemble(M.trend(close, 200),
                                           M.momentum_xs(close, 126, 3),
                                           M.risk_parity(close)), {}),
        "CRIPTO trend200 vt30": (close[cripto], M.trend(close[cripto], 200),
                                 {"vol_target": 0.30}),
        "TRAD momXS 6m k2": (close[trad], M.momentum_xs(close[trad], 126, 2), {}),
        "60/40 + 5% BTC": (close, M.pesos_fijos(
            close, {"SPY": 0.57, "TLT": 0.38, "BTC-USD": 0.05}), {"rebalance": 21}),
    }
    filas = []
    for nombre, (cl, tw, kw) in defs.items():
        base = motor.metricas(motor.simular(cl, tw, **kw)[0])["cagr"]
        for mult in (1, 3, 5):
            m = motor.metricas(motor.simular(cl, tw, cost_mult=mult, **kw)[0])
            filas.append({"estrategia": nombre, "costo_x": mult, "cagr": m["cagr"],
                          "sharpe": m["sharpe"], "pct_conservado": m["cagr"] / base
                          if base else np.nan})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ main ----
def pr(df, pcts=(), idx=False):
    v = df.copy()
    for c in pcts:
        if c in v:
            v[c] = (v[c] * 100).round(2)
    print(v.round(3).to_string(index=idx))


def main() -> int:
    close = cargar({t: t for t in ["BTC-USD"] + TRAD})
    print("=" * 100)
    print(f"  BLOQUE 3 - ATAQUES | universo BTC + 6 clases | "
          f"{close.index[0].date()} -> {close.index[-1].date()} "
          f"({len(close)} ruedas = {len(close)/252:.1f} anios)")
    print("=" * 100)

    print("\n  A) PORCENTAJE OPTIMO DE BTC EN EL 60/40 (a igual riesgo)")
    a = bloque_pct_optimo(close)
    a.to_csv(SALIDA / "ataque_a_pct_btc.csv", index=False)
    piv = a.pivot(index="pct_btc", columns="tramo", values="cagr_ir") * 100
    print(piv.round(2).to_string())
    print("\n     optimo por tramo (donde cae el maximo de CAGR a igual riesgo):")
    for t in piv.columns:
        print(f"       {t:12s} -> {piv[t].idxmax():.0%} de BTC "
              f"({piv[t].max():.2f}% CAGR)")
    pivs = a.pivot(index="pct_btc", columns="tramo", values="sharpe")
    print("\n     optimo por Sharpe:")
    for t in pivs.columns:
        print(f"       {t:12s} -> {pivs[t].idxmax():.0%} de BTC "
              f"(Sharpe {pivs[t].max():.2f})")

    print("\n" + "=" * 100)
    print("  B) FRECUENCIA DE REBALANCEO")
    b = bloque_rebalanceo(close)
    b.to_csv(SALIDA / "ataque_b_rebalanceo.csv", index=False)
    pr(b[["estrategia", "rebalanceo", "cagr", "sharpe", "max_dd", "turnover_anual"]],
       ("cagr", "max_dd"))

    print("\n" + "=" * 100)
    print("  C) EXCLUYENDO LOS BULLS (fuera 2017 y 2020-2021)")
    c = bloque_sin_bulls(close)
    c.to_csv(SALIDA / "ataque_c_sin_bulls.csv", index=False)
    pr(c[["estrategia", "factor", "cagr", "sharpe", "max_dd", "años"]].sort_values(
        "cagr", ascending=False), ("cagr", "max_dd"))

    print("\n" + "=" * 100)
    print("  D) POR SUB-PERIODO (a igual riesgo, CAGR %)")
    d = bloque_subperiodos(close)
    d.to_csv(SALIDA / "ataque_d_subperiodos.csv", index=False)
    piv = d.pivot(index="estrategia", columns="tramo", values="cagr") * 100
    print(piv.round(2).to_string())

    print("\n" + "=" * 100)
    print("  E) AÑO POR AÑO (%)")
    e = bloque_anual(close)
    e.to_csv(SALIDA / "ataque_e_anual.csv")
    print((e * 100).round(1).to_string())

    print("\n" + "=" * 100)
    print("  F) LASTRE: cuanto tiene que rendir BTC de MENOS para empatar")
    f = bloque_lastre(close)
    f.to_csv(SALIDA / "ataque_f_lastre.csv", index=False)
    piv = f.pivot(index="lastre_btc_anual", columns="estrategia", values="vs_6040_pp")
    print("     ventaja sobre el 60/40 en puntos de CAGR, a igual riesgo:")
    print(piv.round(2).to_string())

    print("\n" + "=" * 100)
    print("  G) RUINA Y VENTANAS RODANTES DE 3 AÑOS")
    g = bloque_ruina_y_ventanas(close)
    g.to_csv(SALIDA / "ataque_g_ruina.csv", index=False)
    pr(g, ("p_ruina50", "p_año_neg", "dd_p90", "ret_p5", "vent3a_gana_al_6040"))

    print("\n" + "=" * 100)
    print("  H) COSTOS AL TRIPLE Y AL QUINTUPLE")
    h = bloque_costos(close)
    h.to_csv(SALIDA / "ataque_h_costos.csv", index=False)
    pr(h, ("cagr", "pct_conservado"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
