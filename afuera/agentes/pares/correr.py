"""
AFUERA / PARES — la corrida principal.

Orden deliberado: primero el CONJUNTO con una config fija (para que el numero
que se reporta no sea el del par que mejor salio), despues la grilla a nivel
CARTERA (una sola eleccion sobre 40 pares, no 40 elecciones), y recien al final
la comparacion a igual riesgo contra el 60/40.

Ventanas:
  - PRINCIPAL 2002-07-31 -> hoy. Arranca cuando hay >=30 de los 40 pares vivos
    y cuando existe TLT, que es lo que hace posible la vara 60/40.
  - LARGA 1981-09-23 -> hoy (>=10 pares). Sirve para estabilidad, con el
    asterisco de que cobrarle 5 pb por lado a una operacion de 1985 es
    anacronico: en esa epoca el spread era de 1/8 de dolar (~50 pb) y la
    comision fija. La ventana larga infla el resultado a favor de la estrategia.

Correr:  .venv/Scripts/python.exe afuera/agentes/pares/correr.py
"""

from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from afuera import lab
from afuera.agentes.pares import backtest as B
from afuera.agentes.pares import motor, pares
from afuera.agentes.pares.datos_pares import cargar, serie

warnings.filterwarnings("ignore")
AQUI = Path(__file__).resolve().parent
pd.set_option("display.width", 230, "display.max_columns", 50)

INI_PRINCIPAL = "2002-07-31"
INI_LARGA = "1981-09-23"

BASE = dict(w_z=60, entrada=2.0, salida=0.5, hedge=None, stop=None)


def tasa_corta() -> pd.Series:
    """Retorno diario del efectivo, del rendimiento de la letra a 13 semanas."""
    irx = serie("^IRX") / 100.0
    return (irx / lab.TRADING_DAYS).rename("cash")


def resumen(nombre, curva, extra=None):
    m = lab.metricas(curva)
    d = {"estrategia": nombre, "cagr": m["cagr"], "sharpe": m["sharpe"],
         "max_dd": m["max_dd"], "vol": m["vol"], "calmar": m["calmar"]}
    if extra:
        d.update(extra)
    return d


# ---------------------------------------------------------------------------
def bloque1_conjunto():
    print("\n" + "=" * 100)
    print("BLOQUE 1 — EL CONJUNTO con una config fija (z 60d, entrada 2,0, salida 0,5, ratio 1:1)")
    print("=" * 100)
    curva, tab, R = B.cartera(pares.PARES, desde=INI_PRINCIPAL, **BASE)
    tab = tab.sort_values("sharpe", ascending=False)
    tab.to_csv(AQUI / "conjunto_por_par.csv", index=False)

    print(f"\nVentana {curva.index[0].date()} -> {curva.index[-1].date()} "
          f"({(curva.index[-1]-curva.index[0]).days/365.25:.1f} anios), {len(tab)} pares\n")
    print(tab.round(3).to_string(index=False))

    print("\n--- el conjunto, no el mejor ---")
    print(f"  pares con CAGR > 0:      {(tab['cagr'] > 0).sum()} de {len(tab)}")
    print(f"  pares con Sharpe > 0,5:  {(tab['sharpe'] > 0.5).sum()} de {len(tab)}")
    print(f"  CAGR    mediana {tab['cagr'].median():.2%} | media {tab['cagr'].mean():.2%} "
          f"| mejor {tab['cagr'].max():.2%} | peor {tab['cagr'].min():.2%}")
    print(f"  Sharpe  mediana {tab['sharpe'].median():.2f} | mejor {tab['sharpe'].max():.2f} "
          f"| peor {tab['sharpe'].min():.2f}")
    print(f"  trades/mes por par: mediana {tab['trades_mes'].median():.2f}")
    print(f"  bruta media por par: {tab['bruta_media'].mean():.2f} (neta ~0) | "
          f"% del tiempo con posicion: {tab['pct_en_mercado'].mean():.0%}")

    m = lab.metricas(curva)
    print("\n--- CARTERA equiponderada de los 40 pares ---")
    print(f"  CAGR {m['cagr']:.2%} | Sharpe {m['sharpe']:.2f} | MaxDD {m['max_dd']:.2%} "
          f"| vol {m['vol']:.2%} | Calmar {m['calmar']:.2f}")
    tm = tab["trades_mes"].sum()
    print(f"  trades/mes de la CARTERA entera: {tm:.1f} "
          f"({tm*12:.0f} por anio, {len(tab)} pares)")
    print(f"  exposicion BRUTA media de la cartera: {tab['pct_en_mercado'].mean():.0%} "
          f"del capital | NETA ~0%")
    return curva, tab, R


# ---------------------------------------------------------------------------
def bloque2_grilla():
    print("\n" + "=" * 100)
    print("BLOQUE 2 — GRILLA a nivel CARTERA (una eleccion sobre 40 pares, no 40 elecciones)")
    print("=" * 100)
    t0 = time.time()
    filas, curvas = [], {}
    for w_z in (20, 60, 120, 250):
        for entrada in (1.0, 1.5, 2.0, 2.5):
            for salida in (0.0, 0.5):
                for hedge in (None, 250):
                    for stop in (None, 4.0):
                        cfg = dict(w_z=w_z, entrada=entrada, salida=salida,
                                   hedge=hedge, stop=stop)
                        c, tab, _ = B.cartera(pares.PARES, desde=INI_PRINCIPAL, **cfg)
                        if c is None:
                            continue
                        m = lab.metricas(c)
                        k = (f"z{w_z}|e{entrada}|s{salida}|"
                             f"h{hedge or 'ratio'}|st{stop or '-'}")
                        curvas[k] = c
                        filas.append({"config": k, **cfg, "hedge": hedge or 0,
                                      "stop": stop or 0,
                                      "cagr": m["cagr"], "sharpe": m["sharpe"],
                                      "max_dd": m["max_dd"], "vol": m["vol"],
                                      "trades_mes_cartera": tab["trades_mes"].sum(),
                                      "pares_pos": int((tab["cagr"] > 0).sum())})
    g = pd.DataFrame(filas)
    g.attrs["curvas"] = curvas
    g.to_csv(AQUI / "grilla.csv", index=False)
    print(f"\n{len(g)} configs en {time.time()-t0:.0f}s\n")
    print("--- top 10 por Sharpe ---")
    print(g.sort_values("sharpe", ascending=False).head(10).round(3).to_string(index=False))
    print("\n--- top 10 por CAGR ---")
    print(g.sort_values("cagr", ascending=False).head(10).round(3).to_string(index=False))
    print("\n--- la grilla entera (que es lo que importa) ---")
    print(f"  Sharpe: mediana {g['sharpe'].median():.2f} | p25 {g['sharpe'].quantile(.25):.2f} "
          f"| p75 {g['sharpe'].quantile(.75):.2f} | max {g['sharpe'].max():.2f}")
    print(f"  CAGR:   mediana {g['cagr'].median():.2%} | p25 {g['cagr'].quantile(.25):.2%} "
          f"| p75 {g['cagr'].quantile(.75):.2%} | max {g['cagr'].max():.2%}")
    print(f"  configs con CAGR > 0: {(g['cagr']>0).sum()} de {len(g)}")
    print(f"  configs con CAGR > 8%: {(g['cagr']>0.08).sum()} de {len(g)}")
    return g


# ---------------------------------------------------------------------------
def bloque3_estabilidad(g: pd.DataFrame):
    print("\n" + "=" * 100)
    print("BLOQUE 3 — ESTABILIDAD: la zona ganadora, ¿se queda quieta entre mitades?")
    print("=" * 100)
    curvas = g.attrs["curvas"]
    cualquiera = next(iter(curvas.values()))
    corte = cualquiera.index[len(cualquiera) // 2]
    print(f"\ncorte: {corte.date()}")
    print("(las mitades se obtienen CORTANDO la curva completa, no re-simulando: asi")
    print(" la mitad 2 conserva el calentamiento del z-score que un operador real")
    print(" habria tenido, en vez de arrancar ciego)")

    def por_mitades(c):
        c1 = c.loc[c.index <= corte]
        c2 = c.loc[c.index >= corte]
        return lab.metricas(c1), lab.metricas(c2 / c2.iloc[0])

    filas = []
    for _, r in g.sort_values("sharpe", ascending=False).head(8).iterrows():
        m1, m2 = por_mitades(curvas[r["config"]])
        filas.append({"config": r["config"], "cagr_full": r["cagr"],
                      "sharpe_full": r["sharpe"],
                      "cagr_m1": m1["cagr"], "cagr_m2": m2["cagr"],
                      "sharpe_m1": m1["sharpe"], "sharpe_m2": m2["sharpe"]})
    e = pd.DataFrame(filas)
    e.to_csv(AQUI / "estabilidad.csv", index=False)
    print("\n" + e.round(3).to_string(index=False))

    # ¿el optimo salta de lugar?
    m1_all, m2_all = [], []
    for k, c in curvas.items():
        m1, m2 = por_mitades(c)
        m1_all.append((k, m1["sharpe"]))
        m2_all.append((k, m2["sharpe"]))
    s1 = pd.Series(dict(m1_all)).sort_values(ascending=False)
    s2 = pd.Series(dict(m2_all)).sort_values(ascending=False)
    top1, top2 = set(s1.head(5).index), set(s2.head(5).index)
    print(f"\ntop-5 mitad 1: {list(top1)}")
    print(f"top-5 mitad 2: {list(top2)}")
    print(f"coinciden: {len(top1 & top2)} de 5   "
          f"({'ESTABLE' if len(top1 & top2) >= 2 else 'SALTA DE ZONA'})")
    print(f"correlacion de rangos entre mitades: {s1.rank().corr(s2.rank(), method='spearman'):.2f}")
    return corte


# ---------------------------------------------------------------------------
def bloque4_igual_riesgo(curva_base, g, corte):
    print("\n" + "=" * 100)
    print("BLOQUE 4 — A IGUAL RIESGO contra el 60/40")
    print("=" * 100)
    ini, fin = curva_base.index[0], curva_base.index[-1]
    vara = B.vara_6040(ini, fin)
    mv = lab.metricas(vara)
    print(f"\nVARA 60/40 ({ini.date()} -> {fin.date()}): CAGR {mv['cagr']:.2%} | "
          f"Sharpe {mv['sharpe']:.2f} | MaxDD {mv['max_dd']:.2%} | vol {mv['vol']:.2%}")

    mejor = g.sort_values("sharpe", ascending=False).iloc[0]
    cfg_mejor = mejor["config"]
    c_mejor = g.attrs["curvas"][cfg_mejor]

    cash = tasa_corta().reindex(curva_base.index).ffill().fillna(0.0)
    print(f"tasa corta media del periodo: {cash.mean()*lab.TRADING_DAYS:.2%} anual")

    filas = []
    for nombre, c in [("pares BASE (z60 e2,0 s0,5)", curva_base),
                      (f"pares MEJOR de grilla [{cfg_mejor}]", c_mejor)]:
        m = lab.metricas(c)
        f_obj = mv["vol"] / m["vol"]
        r = c.pct_change().fillna(0.0)

        # (a) retail Reg-T: bruto maximo 2x, efectivo al 0%, financiar al 2%
        f_ret = min(f_obj, 2.0)
        c_ret = (1 + f_ret * r - B.COSTO_FINANCIAR_ANUAL * max(f_ret - 1, 0) / lab.TRADING_DAYS).cumprod()
        # (b) prime broker: el colateral rinde la tasa corta, se apalanca a f
        c_pb = (1 + cash.values + f_obj * r.values).cumprod()
        c_pb = pd.Series(c_pb, index=c.index)

        filas.append(resumen(f"{nombre} 1x", c, {"factor": 1.0}))
        filas.append(resumen(f"{nombre} retail max 2x", c_ret, {"factor": f_ret}))
        filas.append(resumen(f"{nombre} prime a igual riesgo", c_pb, {"factor": f_obj}))
    filas.append(resumen("VARA 60/40", vara, {"factor": 1.0}))
    r4 = pd.DataFrame(filas)
    r4.to_csv(AQUI / "igual_riesgo.csv", index=False)
    print("\n" + r4.round(4).to_string(index=False))

    print("\n--- lo mismo, mitad por mitad (config BASE) ---")
    filas = []
    for etq, d, h in [("mitad 1", INI_PRINCIPAL, corte), ("mitad 2", corte, None)]:
        c, _, _ = B.cartera(pares.PARES, desde=d, hasta=h, **BASE)
        v = B.vara_6040(c.index[0], c.index[-1])
        mv2 = lab.metricas(v)
        m = lab.metricas(c)
        f = mv2["vol"] / m["vol"]
        ch = tasa_corta().reindex(c.index).ffill().fillna(0.0)
        cpb = pd.Series((1 + ch.values + f * c.pct_change().fillna(0).values).cumprod(), index=c.index)
        fr = min(f, 2.0)
        cre = (1 + fr * c.pct_change().fillna(0) - B.COSTO_FINANCIAR_ANUAL * max(fr - 1, 0) / lab.TRADING_DAYS).cumprod()
        filas.append({"tramo": etq, "desde": c.index[0].date(), "hasta": c.index[-1].date(),
                      "pares_1x_cagr": m["cagr"], "pares_1x_sharpe": m["sharpe"],
                      "factor": f, "pares_retail2x_cagr": lab.metricas(cre)["cagr"],
                      "pares_prime_cagr": lab.metricas(cpb)["cagr"],
                      "vara6040_cagr": mv2["cagr"], "vara6040_sharpe": mv2["sharpe"]})
    r4b = pd.DataFrame(filas)
    r4b.to_csv(AQUI / "igual_riesgo_mitades.csv", index=False)
    print(r4b.round(4).to_string(index=False))
    return cfg_mejor, c_mejor, vara


# ---------------------------------------------------------------------------
def bloque5_robustez(curva_base, cfg_mejor):
    print("\n" + "=" * 100)
    print("BLOQUE 5 — COSTOS, RUINA, WALK-FORWARD")
    print("=" * 100)
    print("\n--- costos al triple (comision Y prestamo) ---")
    filas = []
    for cm in (1.0, 2.0, 3.0, 5.0):
        c, tab, _ = B.cartera(pares.PARES, desde=INI_PRINCIPAL, cost_mult=cm, **BASE)
        m = lab.metricas(c)
        filas.append({"cost_mult": cm, "pb_por_lado": 5 * cm, "prestamo_anual": f"{0.5*cm:.1f}%",
                      "cagr": m["cagr"], "sharpe": m["sharpe"], "max_dd": m["max_dd"]})
    rc = pd.DataFrame(filas)
    rc["conserva_del_cagr"] = rc["cagr"] / rc["cagr"].iloc[0]
    rc.to_csv(AQUI / "costos.csv", index=False)
    print(rc.round(4).to_string(index=False))

    print("\n--- bootstrap por bloques (5.000 anios sinteticos) ---")
    for etq, c, f in [("cartera 1x", curva_base, 1.0),
                      ("cartera a igual riesgo (prime)", curva_base, None)]:
        if f is None:
            vara = B.vara_6040(curva_base.index[0], curva_base.index[-1])
            f = lab.metricas(vara)["vol"] / lab.metricas(curva_base)["vol"]
            c = (1 + f * curva_base.pct_change().fillna(0.0)).cumprod()
        bs = lab.bootstrap(c)
        print(f"  {etq} (x{f:.2f}): P(ruina 50%) {bs['p_ruina50']:.2%} | "
              f"P(anio negativo) {bs['p_year_neg']:.1%} | DD p90 {bs['dd_p90']:.1%} | "
              f"ret p5 {bs['ret_p5']:.1%} | mediana {bs['ret_p50']:.1%}")

    print("\n--- walk-forward: ventanas anuales contiguas ---")
    r = curva_base.pct_change().dropna()
    v = [float((1 + r.iloc[i:i + 252]).prod() - 1) for i in range(0, len(r) - 252, 252)]
    v = np.array(v)
    print(f"  {len(v)} ventanas | positivas {(v>0).mean():.0%} | mediana {np.median(v):.2%} | "
          f"peor {v.min():.2%} | mejor {v.max():.2%}")


# ---------------------------------------------------------------------------
def bloque6_pares_rotos(tab, R):
    print("\n" + "=" * 100)
    print("BLOQUE 6 — EL PAR QUE SE ROMPE (el riesgo real de la familia)")
    print("=" * 100)
    peores = tab.sort_values("cagr").head(8)
    print("\n--- los 8 peores del conjunto ---")
    print(peores[["par", "familia", "cagr", "sharpe", "max_dd", "trades_mes"]].round(3).to_string(index=False))
    print("\n--- dispersion: que tan lejos esta el mejor del peor ---")
    print(f"  CAGR mejor {tab['cagr'].max():.2%} vs peor {tab['cagr'].min():.2%} "
          f"(rango {tab['cagr'].max()-tab['cagr'].min():.1%})")
    print(f"  MaxDD peor de un par suelto: {tab['max_dd'].min():.1%}")
    print("\n  Con 40 pares equiponderados, el que se rompe cuesta 1/40 del capital.")
    print("  Con 5 pares —lo que un retail puede seguir de verdad— cuesta 1/5.")
    print("\n--- carteras chicas: 500 sorteos de k pares al azar de los 40 ---")
    filas = []
    rng = np.random.default_rng(11)
    cols = list(R.columns)
    for k in (3, 5, 10, 20, 40):
        cagrs, sharpes = [], []
        for _ in range(500 if k < len(cols) else 1):
            sub = rng.choice(cols, size=k, replace=False)
            c = B.cartera_de_columnas(R, sub)
            if c is None:
                continue
            m = lab.metricas(c)
            cagrs.append(m["cagr"])
            sharpes.append(m["sharpe"])
        filas.append({"k_pares": k, "cagr_p5": np.percentile(cagrs, 5),
                      "cagr_mediana": np.median(cagrs), "cagr_p95": np.percentile(cagrs, 95),
                      "sharpe_mediana": np.median(sharpes),
                      "p_cagr_negativo": float(np.mean(np.array(cagrs) < 0))})
    rk = pd.DataFrame(filas)
    rk.to_csv(AQUI / "carteras_chicas.csv", index=False)
    print(rk.round(4).to_string(index=False))


# ---------------------------------------------------------------------------
def bloque7_term_structure():
    print("\n" + "=" * 100)
    print("BLOQUE 7 — ESTRUCTURA TEMPORAL DEL CRUDO (USO vs USL) — carry, no reversion")
    print("=" * 100)
    a, b = pares.TERM_STRUCTURE
    px = cargar([a, b])
    print(f"\n{a}/{b}: {px.index[0].date()} -> {px.index[-1].date()} ({len(px)} ruedas)")
    ma, mb = lab.metricas(px[a] / px[a].iloc[0]), lab.metricas(px[b] / px[b].iloc[0])
    print(f"  hold {a} (frente):   CAGR {ma['cagr']:.2%} | vol {ma['vol']:.2%}")
    print(f"  hold {b} (12 meses): CAGR {mb['cagr']:.2%} | vol {mb['vol']:.2%}")

    filas = []
    # estatico: siempre short el frente, long el largo (cosechar contango)
    for etq, sgn in [("short USO / long USL (contango)", -1.0),
                     ("long USO / short USL (backwardation)", 1.0)]:
        W = pd.DataFrame({a: 0.5 * sgn, b: -0.5 * sgn}, index=px.index)
        c, _ = motor.simular_ls(px, W)
        filas.append(resumen(etq, c))
    # dinamico: el signo lo decide la pendiente reciente del spread
    spread = pares.log_ratio(px[a], px[b])
    for lb in (20, 60, 120):
        sig = -np.sign(spread.diff(lb)).fillna(0.0)
        W = pd.DataFrame({a: 0.5 * sig, b: -0.5 * sig}, index=px.index)
        c, _ = motor.simular_ls(px, W)
        filas.append(resumen(f"dinamico por pendiente {lb}d", c))
    r7 = pd.DataFrame(filas)
    r7.to_csv(AQUI / "term_structure.csv", index=False)
    print("\n" + r7.round(4).to_string(index=False))


# ---------------------------------------------------------------------------
def bloque8_seleccion_honesta(corte):
    print("\n" + "=" * 100)
    print("BLOQUE 8 — SELECCION HONESTA: cointegrar en la mitad 1, operar la mitad 2")
    print("=" * 100)
    seleccionados = []
    for p in pares.PARES:
        a, b = p[0], p[1]
        px = B.precios(a, b)
        px1 = px.loc[(px.index >= pd.Timestamp(INI_PRINCIPAL)) & (px.index <= corte)]
        if len(px1) < 500:
            continue
        eg = pares.engle_granger(px1[a], px1[b])
        if eg["adf_eg"] < -3.34:
            seleccionados.append(p)
    print(f"\ncointegran en la mitad 1 (5%): {len(seleccionados)} de {len(pares.PARES)}")
    print("  " + ", ".join(f"{p[0]}/{p[1]}" for p in seleccionados))

    c_sel, tab_sel, _ = B.cartera(seleccionados, desde=corte, **BASE)
    c_all, tab_all, _ = B.cartera(pares.PARES, desde=corte, **BASE)
    ms, ma = lab.metricas(c_sel), lab.metricas(c_all)
    print(f"\n  operar SOLO los cointegrados en la mitad 2: CAGR {ms['cagr']:.2%} | "
          f"Sharpe {ms['sharpe']:.2f} | MaxDD {ms['max_dd']:.2%}")
    print(f"  operar TODOS en la mitad 2:                  CAGR {ma['cagr']:.2%} | "
          f"Sharpe {ma['sharpe']:.2f} | MaxDD {ma['max_dd']:.2%}")
    print("\n  Si filtrar por cointegracion no mejora nada, el test no aporta informacion")
    print("  aprovechable — que es distinto de que la cointegracion no exista.")


def main():
    curva, tab, R = bloque1_conjunto()
    g = bloque2_grilla()
    corte = bloque3_estabilidad(g)
    cfg_mejor, c_mejor, vara = bloque4_igual_riesgo(curva, g, corte)
    bloque5_robustez(curva, cfg_mejor)
    bloque6_pares_rotos(tab, R)
    bloque7_term_structure()
    bloque8_seleccion_honesta(corte)
    curva.to_csv(AQUI / "curva_cartera.csv")
    print("\nlisto.")


if __name__ == "__main__":
    main()
