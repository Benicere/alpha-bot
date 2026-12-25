"""
ACCIONES INDIVIDUALES — los ataques. Aca se decide si hay algo.

Lo que la corrida amplia NO responde y que decide todo:

  0) La PREMISA. La hipotesis dice "en acciones sueltas hay mas dispersion
     transversal que en ETFs, y un ranking solo puede extraer lo que la
     dispersion ofrece". Eso es una afirmacion sobre los datos y se mide antes
     de discutir estrategias. Si la dispersion no fuera mayor, no habria nada
     que discutir.

  A) La tasa libre de riesgo. 1970-2026 promedio ~4,4% anual en letras, con
     picos del 17%. `lab.metricas` calcula el Sharpe contra CERO — sirve para
     comparar dentro del proyecto, pero sobre 56 anios infla todos los Sharpe
     en ~0,3. Aca se recalcula el Sharpe de verdad (exceso sobre letras) y se
     usa la tasa real para apalancar y desapalancar, en vez de asumir que el
     efectivo no rinde (en 1981 rendia 15%).

  B) El sesgo de supervivencia, MEDIDO. Los 112 papeles estan vivos en 2026.
     Kodak, Lehman, Enron, Sears, Bethlehem Steel NO estan. Se cuantifica
     contra tres indices que SI expulsan a sus muertos: VFINX (S&P 500 con
     dividendos desde 1980), ^SP500TR (desde 1988) y RSP (S&P 500 en partes
     iguales desde 2003 — el unico que ademas neutraliza el efecto de la
     ponderacion, asi que lo que quede contra el es supervivencia + seleccion
     casi puras).

  C) A IGUAL RIESGO contra la vara. Sharpe alto con CAGR bajo no es ventaja.

  D) Estabilidad de la VENTAJA, no del retorno, en tres sub-periodos. Es el
     hueco que el propio `REGISTRO.md` se anoto despues de que su criterio 3
     dejara pasar lo que debia matar.

  E) Concentracion. Si el resultado sale de tener 3 papeles y esos 3 son los
     ganadores mas grandes del siglo, no es una estrategia: es una apuesta a
     nombres que ya sabemos como termino.

Correr:  .venv/Scripts/python.exe -m afuera.agentes.acciones.atacar_acciones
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
from afuera.agentes.acciones import datos_acciones as D
from afuera.agentes.acciones import mec_acciones as MA
from afuera.agentes.acciones import universo as U

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

COSTO = 0.0005
REBAL = 21
SPREAD_PRESTAMO = 0.01
TOPE_APALANCAMIENTO = 2.0

SUBPERIODOS = [("1970-1990", "1970-01-01", "1990-01-01"),
               ("1990-2010", "1990-01-01", "2010-01-01"),
               ("2010-2026", "2010-01-01", "2026-12-31")]


# --------------------------------------------------------------- tasa rf ---
def tasa_libre(idx: pd.DatetimeIndex) -> pd.Series:
    """Retorno diario de letras del Tesoro a 13 semanas (^IRX viene en % anual)."""
    s = D.serie("^IRX").reindex(idx).ffill().bfill() / 100.0
    return s / lab.TRADING_DAYS


def sharpe_exceso(curva: pd.Series, rf_d: pd.Series) -> float:
    r = curva.pct_change().dropna()
    e = r - rf_d.reindex(r.index).fillna(0.0)
    return float(e.mean() / r.std() * np.sqrt(lab.TRADING_DAYS)) if r.std() > 0 else np.nan


def factor_para(curva: pd.Series, vol_obj: float) -> float:
    r = curva.pct_change().fillna(0.0)
    vol = float(r.std() * np.sqrt(lab.TRADING_DAYS))
    return float(np.clip(vol_obj / vol, 0.0, TOPE_APALANCAMIENTO)) if vol > 0 else 1.0


def escalar_a_vol(curva: pd.Series, vol_obj: float, rf_d: pd.Series) -> pd.Series:
    """
    Lleva una curva a `vol_obj` de volatilidad anualizada.

    Si hay que BAJAR el riesgo, la parte que sale del mercado se pone en letras
    y cobra la tasa del dia (no cero: en 1981 el efectivo rendia 15%). Si hay
    que SUBIRLO, la parte prestada paga esa tasa mas 1% de spread de broker.
    Ignorar cualquiera de las dos cosas rompe la comparacion.

    El factor se calcula con la volatilidad de TODA la muestra: no es una
    estrategia operable, es un instrumento de comparacion — y se declara.
    """
    r = curva.pct_change().fillna(0.0)
    f = factor_para(curva, vol_obj)
    rf = rf_d.reindex(r.index).fillna(0.0)
    nueva = f * r + (1.0 - f) * rf - max(0.0, f - 1.0) * SPREAD_PRESTAMO / lab.TRADING_DAYS
    return pd.Series(np.cumprod(1.0 + nueva.values), index=r.index)


# ---------------------------------------------------------- candidatos -----
def candidatos(close: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """La vara y los finalistas de cada familia, incluidas las concentradas."""
    return {
        "VARA hold EW": MA.hold_ew(close),
        "mom 12-1 k3": MA.momentum_xs(close, lb=252, k=3, skip=21),
        "mom 12-1 k5": MA.momentum_xs(close, lb=252, k=5, skip=21),
        "mom 12-1 k10": MA.momentum_xs(close, lb=252, k=10, skip=21),
        "mom 12-1 k20": MA.momentum_xs(close, lb=252, k=20, skip=21),
        "mom 12-0 k3": MA.momentum_xs(close, lb=252, k=3, skip=0),
        "mom 12-1 k10 abs": MA.momentum_xs(close, lb=252, k=10, skip=21, absoluto=True),
        "mom 6m k10": MA.momentum_xs(close, lb=126, k=10, skip=21),
        "lowvol w252 k10": MA.low_vol(close, ventana=252, k=10),
        "lowvol w252 k20": MA.low_vol(close, ventana=252, k=20),
        "lowvol w63 k30": MA.low_vol(close, ventana=63, k=30),
        "invvol w60": MA.inv_vol(close, ventana=60),
        "rev 1s k10": MA.reversion(close, lb=5, k=10),
        "rev 1m k20": MA.reversion(close, lb=21, k=20),
        "rev 3m k20": MA.reversion(close, lb=63, k=20),
        "combo mom+lowvol k20": MA.combo_z(close, {"mom": 1.0, "lowvol": 1.0}, k=20),
        "combo mom+rev k10": MA.combo_z(close, {"mom": 1.0, "rev": 1.0}, k=10),
        "LS mom 12-1 k10": MA.momentum_ls(close, lb=252, k=10, skip=21),
        "LS rev 1m k20": MA.reversion_ls(close, lb=21, k=20),
    }


def curva_de(close, tw, cost_mult=1.0):
    return lab.simular(close, tw, rebalance=REBAL, cost_per_side=COSTO,
                       cost_mult=cost_mult)


# -------------------------------------------------------------- bloques ----
def bloque_dispersion(px: pd.DataFrame, cols_acciones: list[str]) -> pd.DataFrame:
    """
    Mide la premisa: ¿cuanto se separan los retornos de 12 meses entre si?

    Se compara el desvio transversal (dentro de cada fecha) del retorno de 252
    ruedas en tres universos: los 6 ETF de clases de activo, los 9 ETF
    sectoriales y las 112 acciones. Tambien el rango intercuartil, que es menos
    sensible a un outlier.
    """
    filas = []
    grupos = {
        "6 ETF de clases": ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"],
        "9 ETF sectoriales": ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU",
                              "XLV", "XLY"],
        "112 acciones": cols_acciones,
    }
    for nombre, cols in grupos.items():
        disp = [c for c in cols if c in px.columns]
        if len(disp) < 3:
            # los ETF sectoriales viven en el cache de la ronda anterior
            from afuera.agentes.acciones import datos_acciones as DD
            series = {c: DD.serie(c) for c in cols}
            series = {k: v for k, v in series.items() if v is not None}
            if len(series) < 3:
                continue
            sub = pd.DataFrame(series).dropna(how="all")
        else:
            sub = px[disp]
        ret = sub.pct_change(252)
        ret = ret[ret.notna().sum(axis=1) >= 3]
        if ret.empty:
            continue
        # solo se mira una vez por mes para no contar 21 veces el mismo dato
        ret = ret.resample("ME").last().dropna(how="all")
        filas.append({
            "universo": nombre, "n": len(sub.columns),
            "desde": ret.index[0].date(), "hasta": ret.index[-1].date(),
            "desvio_transversal_medio": float(ret.std(axis=1).mean()),
            "rango_intercuartil_medio": float(
                (ret.quantile(0.75, axis=1) - ret.quantile(0.25, axis=1)).mean()),
            "mejor_menos_peor_medio": float((ret.max(axis=1) - ret.min(axis=1)).mean()),
        })
    return pd.DataFrame(filas)


def bloque_supervivencia(px: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    close = px[cols].dropna(how="all")
    curva_ew, _ = curva_de(close, MA.hold_ew(close))
    filas = []
    for ref, etiqueta in (("VFINX", "S&P500 c/dividendos (VFINX)"),
                          ("^SP500TR", "S&P500 total return"),
                          ("RSP", "S&P500 partes iguales (RSP)"),
                          ("^GSPC", "S&P500 solo precio (sin dividendos)")):
        if ref not in px.columns:
            continue
        s = px[ref].dropna()
        ini = max(s.index[0], curva_ew.index[0])
        a = curva_ew.loc[ini:]
        b = s.loc[ini:].reindex(a.index).ffill()
        ma, mb = lab.metricas(a / a.iloc[0]), lab.metricas(b / b.iloc[0])
        filas.append({
            "referencia": etiqueta, "desde": ini.date(),
            "anios": round((a.index[-1] - ini).days / 365.25, 1),
            "cagr_sobrevivientes": ma["cagr"], "cagr_referencia": mb["cagr"],
            "brecha_pp": (ma["cagr"] - mb["cagr"]) * 100,
            "sharpe_sobrev": ma["sharpe"], "sharpe_ref": mb["sharpe"],
            "dd_sobrev": ma["max_dd"], "dd_ref": mb["max_dd"]})
    return pd.DataFrame(filas)


def bloque_igual_riesgo(close, rf_d, etiqueta, universo="") -> pd.DataFrame:
    cands = candidatos(close)
    curvas = {n: curva_de(close, tw)[0] for n, tw in cands.items()}
    vol_obj = lab.metricas(curvas["VARA hold EW"])["vol"]
    filas = []
    for n, c in curvas.items():
        m0 = lab.metricas(c)
        if not np.isfinite(m0.get("vol", np.nan)) or m0["vol"] <= 0:
            continue
        esc = escalar_a_vol(c, vol_obj, rf_d)
        m1 = lab.metricas(esc)
        filas.append({
            "universo": universo, "tramo": etiqueta, "estrategia": n,
            "factor": round(factor_para(c, vol_obj), 2),
            "cagr_bruto": m0["cagr"], "vol_bruto": m0["vol"], "dd_bruto": m0["max_dd"],
            "cagr_ir": m1["cagr"], "vol_ir": m1["vol"], "dd_ir": m1["max_dd"],
            "sharpe_ir": m1["sharpe"], "sharpe_exceso": sharpe_exceso(esc, rf_d)})
    return pd.DataFrame(filas)


def bloque_costos(close) -> pd.DataFrame:
    filas = []
    anios = (close.index[-1] - close.index[0]).days / 365.25
    for n, tw in candidatos(close).items():
        c1, s1 = curva_de(close, tw, 1.0)
        c3, _ = curva_de(close, tw, 3.0)
        c0, _ = curva_de(close, tw, 0.0)
        m1, m3, m0 = lab.metricas(c1), lab.metricas(c3), lab.metricas(c0)
        filas.append({"estrategia": n, "turnover_anual": s1["turnover"] / anios,
                      "cagr_sin_costo": m0["cagr"], "cagr": m1["cagr"],
                      "cagr_x3": m3["cagr"],
                      "retiene_x3": m3["cagr"] / m1["cagr"] if m1["cagr"] > 0 else np.nan})
    return pd.DataFrame(filas)


def bloque_bootstrap(close, rf_d) -> pd.DataFrame:
    cands = candidatos(close)
    curvas = {n: curva_de(close, tw)[0] for n, tw in cands.items()}
    vol_obj = lab.metricas(curvas["VARA hold EW"])["vol"]
    filas = []
    for n, c in curvas.items():
        if not np.isfinite(lab.metricas(c).get("vol", np.nan)):
            continue
        b = lab.bootstrap(escalar_a_vol(c, vol_obj, rf_d))
        if b:
            filas.append({"estrategia": n, **b})
    return pd.DataFrame(filas)


def bloque_walk_forward(close, rf_d) -> pd.DataFrame:
    """
    Ventanas anuales contiguas: ¿cuantas terminan en verde, y en cuantas se le
    gana a la vara? La segunda pregunta es la que importa: ganar el 70% de los
    anios no vale nada si la vara gana el 75%.
    """
    cands = candidatos(close)
    curvas = {n: curva_de(close, tw)[0] for n, tw in cands.items()}
    vol_obj = lab.metricas(curvas["VARA hold EW"])["vol"]
    esc = {n: escalar_a_vol(c, vol_obj, rf_d) for n, c in curvas.items()
           if np.isfinite(lab.metricas(c).get("vol", np.nan))}
    anual = {n: c.resample("YE").last().pct_change().dropna() for n, c in esc.items()}
    vara = anual["VARA hold EW"]
    filas = []
    for n, a in anual.items():
        comun = a.index.intersection(vara.index)
        filas.append({"estrategia": n, "n_anios": len(comun),
                      "anios_positivos": float((a.loc[comun] > 0).mean()),
                      "anios_ganando_a_vara": float(
                          (a.loc[comun] > vara.loc[comun]).mean()),
                      "peor_anio": float(a.loc[comun].min())})
    return pd.DataFrame(filas)


def bloque_concentracion(close) -> pd.DataFrame:
    """¿De cuantos nombres distintos sale el resultado, y de cuales?"""
    filas = []
    for n, tw in candidatos(close).items():
        w = tw[tw.abs().sum(axis=1) > 0]
        if w.empty:
            continue
        tiempo = (w > 0).mean()                    # fraccion del tiempo con peso
        top = tiempo.sort_values(ascending=False).head(6)
        filas.append({"estrategia": n,
                      "nombres_usados": int((tiempo > 0.001).sum()),
                      "top6": ", ".join(f"{t} {v:.0%}" for t, v in top.items())})
    return pd.DataFrame(filas)


def bloque_contra_rsp(px, cols, rf_d) -> pd.DataFrame:
    """
    2003-2026 contra RSP: la unica vara del analisis SIN sesgo de supervivencia.

    RSP es el S&P 500 en partes iguales de verdad: incluye a las empresas que
    despues quebraron, fueron compradas o salieron del indice. Es la misma
    ponderacion que la vara interna, asi que la diferencia contra el aisla
    supervivencia + seleccion.
    """
    close = px[cols].dropna(how="all")
    rsp = px["RSP"].dropna()
    ini = rsp.index[0]
    close = close.loc[ini:]
    rf = rf_d.reindex(close.index).ffill()
    rsp_c = rsp.reindex(close.index).ffill()
    rsp_c = rsp_c / rsp_c.iloc[0]
    m_rsp = lab.metricas(rsp_c)
    vol_obj = m_rsp["vol"]

    filas = [{"estrategia": "VARA RSP (sin sesgo)", "factor": 1.0,
              "cagr_ir": m_rsp["cagr"], "vol_ir": m_rsp["vol"],
              "dd_ir": m_rsp["max_dd"], "sharpe_exceso": sharpe_exceso(rsp_c, rf)}]
    for n, tw in candidatos(close).items():
        c, _ = curva_de(close, tw)
        if not np.isfinite(lab.metricas(c).get("vol", np.nan)):
            continue
        e = escalar_a_vol(c, vol_obj, rf)
        m = lab.metricas(e)
        filas.append({"estrategia": n, "factor": round(factor_para(c, vol_obj), 2),
                      "cagr_ir": m["cagr"], "vol_ir": m["vol"], "dd_ir": m["max_dd"],
                      "sharpe_exceso": sharpe_exceso(e, rf)})
    return pd.DataFrame(filas)


# ------------------------------------------------------------------ main ---
def main() -> int:
    px = U.cargar_todo()
    unis = U.universos(px)
    rf_d_all = tasa_libre(px.index)
    close = px[unis["ANCHO"]].dropna(how="all")
    close28 = px[unis["DOW28"]].dropna(how="all")

    print("=" * 108)
    print("  ACCIONES INDIVIDUALES — ATAQUES")
    print("=" * 108)
    anual_rf = rf_d_all * lab.TRADING_DAYS
    print(f"  Letras del Tesoro 1970-2026: media {anual_rf.mean():.2%} | "
          f"maxima {anual_rf.max():.2%}")
    print("  => todo Sharpe calculado contra CERO en este periodo esta inflado ~0,3.\n")

    # ---- 0) la premisa ----------------------------------------------------
    print("=" * 108)
    print("  0) LA PREMISA — ¿hay mas dispersion transversal en acciones que en ETFs?")
    print("=" * 108)
    disp = bloque_dispersion(px, unis["ANCHO"])
    disp.to_csv(SALIDA / "dispersion.csv", index=False)
    v = disp.copy()
    for c in ("desvio_transversal_medio", "rango_intercuartil_medio",
              "mejor_menos_peor_medio"):
        v[c] = (v[c] * 100).round(1)
    print(v.to_string(index=False))

    # ---- A) supervivencia -------------------------------------------------
    print("\n" + "=" * 108)
    print("  A) SESGO DE SUPERVIVENCIA — cuanto vale tener solo a los que llegaron vivos")
    print("=" * 108)
    sup = bloque_supervivencia(px, unis["ANCHO"])
    sup.to_csv(SALIDA / "supervivencia.csv", index=False)
    v = sup.copy()
    for c in ("cagr_sobrevivientes", "cagr_referencia", "dd_sobrev", "dd_ref"):
        v[c] = (v[c] * 100).round(2)
    print(v.round(2).to_string(index=False))

    # ---- B) igual riesgo, dos universos -----------------------------------
    partes = []
    for nombre, cl in (("ANCHO 112", close), ("DOW28", close28)):
        print("\n" + "=" * 108)
        print(f"  B) A IGUAL RIESGO QUE EL REPARTO IGUAL DEL MISMO UNIVERSO — {nombre}")
        print("=" * 108)
        ir = bloque_igual_riesgo(cl, rf_d_all, "1970-2026", nombre)
        partes.append(ir)
        v = ir.copy()
        for c in ("cagr_bruto", "vol_bruto", "dd_bruto", "cagr_ir", "vol_ir", "dd_ir"):
            v[c] = (v[c] * 100).round(2)
        print(v[["estrategia", "factor", "cagr_bruto", "vol_bruto", "cagr_ir",
                 "dd_ir", "sharpe_ir", "sharpe_exceso"]]
              .sort_values("cagr_ir", ascending=False).round(2).to_string(index=False))

    # ---- C) sub-periodos --------------------------------------------------
    print("\n" + "=" * 108)
    print("  C) POR SUB-PERIODO — ¿la VENTAJA es estable? (universo ANCHO 112)")
    print("=" * 108)
    for et, a, b in SUBPERIODOS:
        tramo = close.loc[a:b]
        partes.append(bloque_igual_riesgo(tramo, tasa_libre(tramo.index), et, "ANCHO 112"))
    for et, a, b in SUBPERIODOS:
        tramo = close28.loc[a:b]
        partes.append(bloque_igual_riesgo(tramo, tasa_libre(tramo.index), et, "DOW28"))
    todo_ir = pd.concat(partes)
    todo_ir.to_csv(SALIDA / "igual_riesgo.csv", index=False)

    orden = [e for e, _, _ in SUBPERIODOS]
    for uni in ("ANCHO 112", "DOW28"):
        sub = todo_ir[(todo_ir.universo == uni)]
        piv = sub.pivot(index="estrategia", columns="tramo", values="cagr_ir") * 100
        piv = piv[["1970-2026"] + orden]
        vara = piv.loc["VARA hold EW"]
        piv["gana_3de3"] = ["SI" if all(piv.loc[e, t] > vara[t] for t in orden) else ""
                            for e in piv.index]
        print(f"\n  --- {uni} — CAGR a igual riesgo (%) por tramo:")
        print(piv.sort_values("1970-2026", ascending=False).round(2).to_string())
        ganan = [e for e in piv.index if piv.loc[e, "gana_3de3"] == "SI"]
        print(f"  >>> Le ganan a la vara A IGUAL RIESGO en LOS TRES sub-periodos: "
              f"{ganan if ganan else 'NINGUNA'}")

    # ---- D) costos --------------------------------------------------------
    print("\n" + "=" * 108)
    print("  D) COSTOS — turnover anual y que queda con costos al triple (ANCHO 112)")
    print("=" * 108)
    cos = bloque_costos(close)
    cos.to_csv(SALIDA / "costos.csv", index=False)
    v = cos.copy()
    for c in ("cagr_sin_costo", "cagr", "cagr_x3"):
        v[c] = (v[c] * 100).round(2)
    print(v.sort_values("turnover_anual", ascending=False).round(2).to_string(index=False))

    # ---- E) walk-forward --------------------------------------------------
    print("\n" + "=" * 108)
    print("  E) VENTANAS ANUALES (a igual riesgo) — positivas y ganandole a la vara")
    print("=" * 108)
    for nombre, cl in (("ANCHO 112", close), ("DOW28", close28)):
        wf = bloque_walk_forward(cl, rf_d_all)
        wf["universo"] = nombre
        wf.to_csv(SALIDA / f"walkforward_{nombre.split()[0]}.csv", index=False)
        v = wf.copy()
        for c in ("anios_positivos", "anios_ganando_a_vara", "peor_anio"):
            v[c] = (v[c] * 100).round(1)
        print(f"\n  --- {nombre}")
        print(v.sort_values("anios_ganando_a_vara", ascending=False).to_string(index=False))

    # ---- F) ruina ---------------------------------------------------------
    print("\n" + "=" * 108)
    print("  F) BOOTSTRAP POR BLOQUES (a igual riesgo) — P(perder la mitad) en un anio")
    print("=" * 108)
    bs = bloque_bootstrap(close, rf_d_all)
    bs.to_csv(SALIDA / "bootstrap.csv", index=False)
    v = bs.copy()
    for c in ("dd_p90", "ret_p5", "ret_p50", "p_year_neg", "p_ruina50"):
        v[c] = (v[c] * 100).round(2)
    print(v.round(2).to_string(index=False))

    # ---- G) concentracion -------------------------------------------------
    print("\n" + "=" * 108)
    print("  G) CONCENTRACION — de cuantos nombres sale el resultado (DOW28)")
    print("=" * 108)
    con = bloque_concentracion(close28)
    con.to_csv(SALIDA / "concentracion.csv", index=False)
    print(con.to_string(index=False))

    # ---- H) contra RSP ----------------------------------------------------
    print("\n" + "=" * 108)
    print("  H) 2003-2026 CONTRA RSP — la unica vara SIN sesgo de supervivencia")
    print("=" * 108)
    rsp = bloque_contra_rsp(px, unis["ANCHO"], rf_d_all)
    rsp.to_csv(SALIDA / "contra_rsp.csv", index=False)
    v = rsp.copy()
    for c in ("cagr_ir", "vol_ir", "dd_ir"):
        v[c] = (v[c] * 100).round(2)
    print(v.sort_values("cagr_ir", ascending=False).round(2).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
