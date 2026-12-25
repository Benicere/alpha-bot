"""
Los ataques. Pasar el grid no es evidencia: el grid lo escribi yo.

A - A IGUAL RIESGO contra el 60/40 (la unica comparacion honesta).
B - Estabilidad de la VENTAJA por mitades (no del retorno absoluto: ese es el
    hueco que el REGISTRO se auto-detecto y que hay que no repetir).
C - El peor DIA, y el peor dia corregido por lo que realmente paso en feb-2018.
D - Bootstrap: P(perder 50%) y P(perder 90%).
E - De donde sale el retorno: concentracion en pocos dias.
F - El agujero de 2008: el VRP crudo desde 1990, que si lo contiene.
G - Sesgo de supervivencia: XIV no esta en ninguna serie porque murio.
"""
from __future__ import annotations
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
import numpy as np
import pandas as pd
from afuera import lab
from afuera.datos import cargar
from instrumentos import construir, COSTO_VOL, COSTO_ETF
from correr import pesos, INI, FIN

SAL = pathlib.Path(__file__).parent
pd.set_option("display.width", 220)


def escalar(curva: pd.Series, f: float) -> pd.Series:
    """Lleva una curva a f veces su riesgo. f<1 = parte en efectivo al 0%."""
    r = curva.pct_change().fillna(0.0) * f
    return (1 + r).cumprod()


def fila(nombre, curva, factor=1.0):
    m = lab.metricas(curva)
    d = curva.pct_change().dropna()
    return {"estrategia": nombre, "factor": round(factor, 3),
            "cagr": m["cagr"], "vol": m["vol"], "sharpe": m["sharpe"],
            "max_dd": m["max_dd"], "peor_dia": float(d.min())}


def main():
    px, sig = construir()
    px, sig = px.loc[INI:FIN], sig.loc[INI:FIN]
    ok = px[["SPY", "TLT", "LONGVOL", "SHORT1X"]].notna().all(axis=1) & sig["TS"].notna()
    px, sig = px[ok], sig[ok]
    idx = px.index
    ts_en = (sig["TS"] < 1.00).astype(float)

    def curva_de(nombre):
        if nombre == "60/40":
            return lab.simular(px[["SPY", "TLT"]], pesos(idx, SPY=0.6, TLT=0.4),
                               cost_per_side=COSTO_ETF)[0]
        if nombre == "hold SPY":
            return lab.simular(px[["SPY"]], pesos(idx, SPY=1.0),
                               cost_per_side=COSTO_ETF)[0]
        if nombre == "shortvol TS<1 (1x)":
            return lab.simular(px[["SHORT1X"]], pesos(idx, SHORT1X=ts_en),
                               cost_per_side=COSTO_VOL)[0]
        if nombre == "shortvol TS<1 (0.5x)":
            return lab.simular(px[["SHORT05X"]], pesos(idx, SHORT05X=ts_en),
                               cost_per_side=COSTO_VOL)[0]
        if nombre == "hold shortvol 1x":
            return lab.simular(px[["SHORT1X"]], pesos(idx, SHORT1X=1.0),
                               cost_per_side=COSTO_VOL)[0]
        if nombre == "10% sv + 90% 60/40":
            return lab.simular(px[["SPY", "TLT", "SHORT05X"]],
                               pesos(idx, SPY=.54, TLT=.36, SHORT05X=ts_en * .10),
                               cost_per_side=COSTO_VOL)[0]
        if nombre == "SPY + 5% longvol si TS>1.05":
            en = (sig["TS"] > 1.05).astype(float)
            return lab.simular(px[["SPY", "LONGVOL"]],
                               pesos(idx, SPY=0.95, LONGVOL=en * 0.05),
                               cost_per_side=COSTO_VOL)[0]
        raise KeyError(nombre)

    CAND = ["shortvol TS<1 (1x)", "shortvol TS<1 (0.5x)", "hold shortvol 1x",
            "10% sv + 90% 60/40", "SPY + 5% longvol si TS>1.05"]

    # ================= A - A IGUAL RIESGO ==================================
    print("=" * 100)
    print("A - A IGUAL RIESGO QUE EL 60/40 (vol objetivo = la del 60/40)")
    print("=" * 100)
    vara = curva_de("60/40")
    vobj = lab.metricas(vara)["vol"]
    cspy = curva_de("hold SPY")
    fspy = vobj / lab.metricas(cspy)["vol"]
    filas = [fila("VARA 60/40", vara),
             fila("hold SPY (escalado)", escalar(cspy, fspy), fspy)]
    for c in CAND:
        cu = curva_de(c)
        f = vobj / lab.metricas(cu)["vol"]
        filas.append(fila(c, escalar(cu, f), f))
    a = pd.DataFrame(filas)
    a.to_csv(SAL / "ataque_a_igual_riesgo.csv", index=False)
    for k in ("cagr", "vol", "max_dd", "peor_dia"):
        a[k] = (a[k] * 100).round(2)
    a["sharpe"] = a["sharpe"].round(3)
    print(a.to_string(index=False))
    print("\n  vol objetivo = {:.2f}%".format(vobj * 100))

    # ================= B - ESTABILIDAD DE LA VENTAJA ========================
    print("\n" + "=" * 100)
    print("B - ESTABILIDAD DE LA VENTAJA: CAGR a igual riesgo, mitad por mitad")
    print("=" * 100)
    medio = idx[len(idx) // 2]
    out = []
    tramos = (("mitad1 {}->{}".format(idx[0].date(), medio.date()), slice(None, medio)),
              ("mitad2 {}->{}".format(medio.date(), idx[-1].date()), slice(medio, None)))
    for et, sl in tramos:
        v = curva_de("60/40").loc[sl]
        vo = lab.metricas(v)["vol"]
        r = {"mitad": et, "VARA 60/40": lab.metricas(v)["cagr"]}
        for c in CAND:
            cu = curva_de(c).loc[sl]
            f = vo / lab.metricas(cu)["vol"]
            r[c] = lab.metricas(escalar(cu, f))["cagr"]
        out.append(r)
    b = pd.DataFrame(out).set_index("mitad")
    b.to_csv(SAL / "ataque_b_mitades.csv")
    print((b * 100).round(2).to_string())
    print("\n  ventaja sobre el 60/40, en puntos de CAGR a igual riesgo:")
    vent = b.drop(columns=["VARA 60/40"]).sub(b["VARA 60/40"], axis=0)
    print((vent * 100).round(2).to_string())

    # ================= C - EL PEOR DIA ======================================
    print("\n" + "=" * 100)
    print("C - EL PEOR DIA (y lo que el sintetico se come)")
    print("=" * 100)
    svxy = cargar({"SVXY": ""})["SVXY"].pct_change().dropna()
    filas = []
    for c in CAND + ["60/40", "hold SPY"]:
        d = curva_de(c).pct_change().dropna()
        filas.append({"estrategia": c, "peor_dia": d.min(),
                      "fecha_peor": d.idxmin().date(),
                      "5_peores": ", ".join("{:.1f}%".format(x * 100)
                                            for x in d.nsmallest(5))})
    cdf = pd.DataFrame(filas)
    cdf.to_csv(SAL / "ataque_c_peor_dia.csv", index=False)
    cdf["peor_dia"] = (cdf["peor_dia"] * 100).round(1)
    print(cdf.to_string(index=False))
    print("\n  REALIDAD: SVXY (el -1x que existia) el {} hizo {:.1f}%".format(
        svxy.idxmin().date(), svxy.min() * 100))
    peor_sint = curva_de("hold shortvol 1x").pct_change().min() * 100
    print("  El sintetico de esta corrida dice {:.1f}%.".format(peor_sint))
    print("  Un short vol sin filtro perdio ~91% esa semana, no lo que dice la tabla.")

    # ================= D - BOOTSTRAP / RUINA ================================
    print("\n" + "=" * 100)
    print("D - BOOTSTRAP POR BLOQUES: 5000 anios sinteticos")
    print("=" * 100)
    filas = []
    for c in CAND + ["60/40", "hold SPY"]:
        filas.append({"estrategia": c, **lab.bootstrap(curva_de(c))})
    d = pd.DataFrame(filas)
    d.to_csv(SAL / "ataque_d_ruina.csv", index=False)
    for k in ("dd_p90", "ret_p5", "ret_p50", "p_year_neg", "p_ruina50"):
        d[k] = (d[k] * 100).round(1)
    print(d.to_string(index=False))

    # ================= E - CONCENTRACION ====================================
    print("\n" + "=" * 100)
    print("E - DE DONDE SALE EL RETORNO: sacar los N mejores dias")
    print("=" * 100)
    filas = []
    for c in ["shortvol TS<1 (1x)", "hold shortvol 1x", "60/40", "hold SPY"]:
        r = curva_de(c).pct_change().dropna()
        row = {"estrategia": c, "total": (1 + r).prod() - 1}
        for n in (5, 10, 20):
            rr = r.copy()
            rr[rr.nlargest(n).index] = 0.0
            row["sin_top{}".format(n)] = (1 + rr).prod() - 1
        filas.append(row)
    e = pd.DataFrame(filas)
    e.to_csv(SAL / "ataque_e_concentracion.csv", index=False)
    for k in [c for c in e.columns if c != "estrategia"]:
        e[k] = (e[k] * 100).round(0)
    print(e.to_string(index=False))

    # ================= F - EL AGUJERO DE 2008 ===============================
    print("\n" + "=" * 100)
    print("F - EL AGUJERO DE 2008: el VRP crudo desde 1990 (diagnostico, NO negociable)")
    print("=" * 100)
    vix = cargar({"^VIX": ""})["^VIX"]
    spy = cargar({"SPY": ""})["SPY"]
    j = pd.DataFrame({"vix": vix, "spy": spy}).dropna()
    r = j["spy"].pct_change()
    # RV de los 21 dias SIGUIENTES. Es diagnostico ex-post, no una senal.
    rv_fwd = r.shift(-1).rolling(21).std().shift(-20) * np.sqrt(252) * 100
    vrp = (j["vix"] - rv_fwd).dropna()
    print("  muestra {} -> {}  ({} dias)".format(
        vrp.index[0].date(), vrp.index[-1].date(), len(vrp)))
    print("  VRP medio {:+.2f} puntos de vol | mediana {:+.2f} | % dias >0: {:.1f}%".format(
        vrp.mean(), vrp.median(), (vrp > 0).mean() * 100))
    por_anio = vrp.groupby(vrp.index.year).mean()
    print("\n  VRP medio por anio (los 8 peores):")
    print(por_anio.nsmallest(8).round(2).to_string())
    print("\n  VRP medio dentro y fuera de la muestra negociable:")
    print("    1990-2010 (NO esta en el backtest): {:+.2f}".format(vrp.loc[:"2010"].mean()))
    print("    2011-2026 (SI esta):                {:+.2f}".format(vrp.loc["2011":].mean()))
    print("    2008 solo:                          {:+.2f}".format(vrp.loc["2008"].mean()))
    por_anio.to_frame("vrp_medio").to_csv(SAL / "ataque_f_vrp_por_anio.csv")

    # ================= G - SUPERVIVENCIA ====================================
    print("\n" + "=" * 100)
    print("G - SESGO DE SUPERVIVENCIA")
    print("=" * 100)
    print("  XIV (Credit Suisse, -1x) tenia ~USD 1.900M el 5/2/2018 y fue liquidado.")
    print("  No esta en Yahoo: no hay serie que descargar. El backtest solo puede")
    print("  usar los que sobrevivieron, y SVXY sobrevivio porque le bajaron el")
    print("  apalancamiento DESPUES del golpe. Medir short vol con SVXY 2011-2026")
    print("  es medir a un boxeador al que le cambiaron de categoria tras el KO.")


if __name__ == "__main__":
    main()
