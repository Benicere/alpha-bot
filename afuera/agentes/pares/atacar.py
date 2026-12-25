"""
AFUERA / PARES — los ataques.

Pasar los criterios que uno mismo escribio no es evidencia. La ronda anterior de
`afuera/` aprendio eso a los golpes: `momXS 6m k2` cumplio los SEIS criterios
pre-registrados y murio igual en los ataques posteriores, porque un criterio mal
escrito deja pasar lo que debia matar.

Los ataques de aca:

  A) ¿DECAYO? Es la pregunta central de esta familia. La literatura de pairs
     trading documenta que el rendimiento cayo fuerte despues de 2002, cuando
     los fondos cuantitativos industrializaron la mecanica. Si la ventaja vive
     antes de 2010, no hay negocio hoy.
  B) ¿Es de verdad neutral al mercado? Un long/short puede ser neutral en
     promedio y estar corto de gamma: gana chiquito casi siempre y se rompe en
     las crisis, que es cuando las relaciones se quiebran todas juntas.
  C) ¿Cuanto gana un trade y cuanto cuesta? Si el margen por operacion es del
     mismo orden que el costo, el edge no existe: lo paga el broker.
  D) ¿Depende de una familia de pares? Jackknife sacando familias enteras.
  E) La vara que de verdad importa para un market-neutral: la LETRA del Tesoro.
     Un neutral que rinde 3% cuando el efectivo rinde 2% no es un negocio.

Correr:  .venv/Scripts/python.exe afuera/agentes/pares/atacar.py
"""

from __future__ import annotations

import sys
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

BASE = dict(w_z=60, entrada=2.0, salida=0.5, hedge=None, stop=None)
INI = "2002-07-31"


def cash_diario(idx):
    return (serie("^IRX") / 100.0 / lab.TRADING_DAYS).reindex(idx).ffill().fillna(0.0)


# ---------------------------------------------------------------------------
def ataque_a_decaimiento(R_larga: pd.DataFrame):
    print("\n" + "=" * 100)
    print("ATAQUE A — ¿DECAYO? (la pregunta central de la familia)")
    print("=" * 100)
    curva = B.cartera_de_columnas(R_larga, R_larga.columns)
    r = curva.pct_change().fillna(0.0)

    print("\n--- retorno por anio calendario de la cartera de pares ---")
    anual = r.groupby(r.index.year).apply(lambda x: (1 + x).prod() - 1)
    ca = cash_diario(r.index)
    cash_anual = ca.groupby(ca.index.year).apply(lambda x: (1 + x).prod() - 1)
    tabla = pd.DataFrame({"pares": anual, "letra_13sem": cash_anual})
    tabla["exceso"] = tabla["pares"] - tabla["letra_13sem"]
    print(tabla.round(4).to_string())
    tabla.to_csv(AQUI / "anual.csv")

    print("\n--- por decada (todo lo disponible) ---")
    filas = []
    for ini, fin in [(1981, 1989), (1990, 1999), (2000, 2009),
                     (2010, 2019), (2020, 2026)]:
        tr = r[(r.index.year >= ini) & (r.index.year <= fin)]
        tc = ca[(ca.index.year >= ini) & (ca.index.year <= fin)]
        if len(tr) < 400:
            continue
        c = (1 + tr).cumprod()
        m = lab.metricas(c)
        filas.append({"tramo": f"{ini}-{fin}", "anios": round(len(tr) / 252, 1),
                      "cagr": m["cagr"], "sharpe": m["sharpe"], "vol": m["vol"],
                      "max_dd": m["max_dd"],
                      "letra": (1 + tc).prod() ** (252 / len(tc)) - 1})
    d = pd.DataFrame(filas)
    d["exceso_sobre_letra"] = d["cagr"] - d["letra"]
    d.to_csv(AQUI / "decadas.csv", index=False)
    print(d.round(4).to_string(index=False))

    print("\n--- Sharpe rodante de 3 anios ---")
    s3 = r.rolling(756).mean() / r.rolling(756).std() * np.sqrt(252)
    s3 = s3.dropna()
    for y in range(s3.index[0].year, 2027, 3):
        v = s3[s3.index.year == y]
        if len(v):
            print(f"  {y}: {v.mean():6.2f}")
    print(f"\n  Sharpe 3a promedio ANTES de 2010: {s3[s3.index.year < 2010].mean():.2f}")
    print(f"  Sharpe 3a promedio DESDE 2010:   {s3[s3.index.year >= 2010].mean():.2f}")
    return curva


# ---------------------------------------------------------------------------
def ataque_b_neutralidad(curva):
    print("\n" + "=" * 100)
    print("ATAQUE B — ¿es neutral al mercado, o esta corta de gamma?")
    print("=" * 100)
    spy = cargar(["SPY"])["SPY"]
    r = curva.pct_change().dropna()
    rs = spy.pct_change().reindex(r.index).dropna()
    r = r.reindex(rs.index)

    beta = float(np.polyfit(rs.values, r.values, 1)[0])
    print(f"\n  correlacion diaria con SPY: {r.corr(rs):+.3f}")
    print(f"  beta a SPY:                 {beta:+.3f}")

    # beta en los peores dias del mercado: ahi es donde importa
    peores = rs.nsmallest(int(len(rs) * 0.05)).index
    b_malos = float(np.polyfit(rs[peores].values, r[peores].values, 1)[0])
    print(f"  beta en el 5% de peores dias de SPY: {b_malos:+.3f}")
    print(f"  retorno medio de los pares en esos dias: {r[peores].mean():+.4%} "
          f"(SPY {rs[peores].mean():+.3%})")

    print("\n--- crisis: ¿se rompen las relaciones todas juntas? ---")
    crisis = {"2008 GFC": ("2008-09-01", "2009-03-31"),
              "2010 flash/eurozona": ("2010-04-20", "2010-07-10"),
              "2011 techo de deuda": ("2011-07-20", "2011-10-10"),
              "2015 China": ("2015-08-01", "2015-09-30"),
              "2018 Q4": ("2018-10-01", "2018-12-31"),
              "2020 covid": ("2020-02-19", "2020-04-30"),
              "2022 inflacion": ("2022-01-01", "2022-10-31"),
              "2023 bancos regionales": ("2023-03-01", "2023-05-01")}
    filas = []
    for k, (d0, d1) in crisis.items():
        tr = r.loc[d0:d1]
        ts = rs.loc[d0:d1]
        if len(tr) < 10:
            continue
        filas.append({"episodio": k, "pares": (1 + tr).prod() - 1,
                      "SPY": (1 + ts).prod() - 1,
                      "peor_dia_pares": tr.min()})
    cr = pd.DataFrame(filas)
    cr.to_csv(AQUI / "crisis.csv", index=False)
    print(cr.round(4).to_string(index=False))

    print("\n--- asimetria de la distribucion diaria ---")
    print(f"  asimetria: {r.skew():+.2f}  (negativa = colas de perdida mas gordas)")
    print(f"  curtosis:  {r.kurtosis():.1f}")
    print(f"  peor dia {r.min():.2%} | mejor dia {r.max():.2%}")
    print(f"  ratio |peor|/mejor: {abs(r.min())/r.max():.2f}")


# ---------------------------------------------------------------------------
def ataque_c_edge_por_trade(tab: pd.DataFrame, curva):
    print("\n" + "=" * 100)
    print("ATAQUE C — ¿cuanto gana un trade y cuanto cuesta?")
    print("=" * 100)
    anios = (curva.index[-1] - curva.index[0]).days / 365.25
    ret_total = float(curva.iloc[-1] - 1.0)
    n_trades = int(tab["trades"].sum())
    print(f"\n  trades totales de la cartera: {n_trades} en {anios:.1f} anios")
    print(f"  trades por mes (cartera):     {n_trades/(anios*12):.1f}")
    print(f"  trades por mes por par:       {tab['trades_mes'].median():.2f} (mediana)")

    # Ganancia por trade SOBRE EL NOMINAL DEL PAR: cada par corre con bruta 1,0
    # de su propia porcion, asi que el retorno acumulado del par dividido por sus
    # trades es lo que dejo cada operacion, ya neta de costos.
    t = tab[tab["trades"] > 0].copy()
    t["ret_total"] = (1 + t["cagr"]) ** t["anios"] - 1
    t["por_trade"] = t["ret_total"] / t["trades"]
    costo_round_trip = 2 * motor.COST_PER_SIDE
    print(f"\n  retorno acumulado de la CARTERA: {ret_total:.1%}")
    print(f"  ganancia NETA media por trade (nominal del par): "
          f"mediana {t['por_trade'].median():.3%} | media {t['por_trade'].mean():.3%}")
    print(f"  costo de ida y vuelta YA cobrado: {costo_round_trip:.3%} "
          f"(+ prestamo {motor.BORROW_ANNUAL:.1%} anual mientras dura la posicion)")
    bruto = t["por_trade"].median() + costo_round_trip
    print(f"  => margen BRUTO por trade ~= {bruto:.3%}, del cual el broker se lleva "
          f"{costo_round_trip/bruto:.0%}")
    print(f"  pares donde el trade medio pierde plata: "
          f"{(t['por_trade'] < 0).sum()} de {len(t)}")
    print("\n  Si el costo se lleva una fraccion grande del margen bruto, cualquier")
    print("  deterioro de spread o comision da vuelta el resultado.")


# ---------------------------------------------------------------------------
def ataque_d_jackknife(R: pd.DataFrame):
    print("\n" + "=" * 100)
    print("ATAQUE D — jackknife: ¿depende de una familia de pares?")
    print("=" * 100)
    fam = {f"{a}/{b}": f for a, b, f, _ in pares.PARES}
    familias = sorted(set(fam.values()))
    base = lab.metricas(B.cartera_de_columnas(R, R.columns))
    print(f"\n  cartera completa: CAGR {base['cagr']:.2%} | Sharpe {base['sharpe']:.2f}")
    filas = []
    for f in familias:
        cols = [c for c in R.columns if fam.get(c) != f]
        m = lab.metricas(B.cartera_de_columnas(R, cols))
        filas.append({"sin_familia": f, "n_pares_fuera": len(R.columns) - len(cols),
                      "cagr": m["cagr"], "sharpe": m["sharpe"],
                      "delta_cagr": m["cagr"] - base["cagr"]})
    j = pd.DataFrame(filas).sort_values("delta_cagr")
    j.to_csv(AQUI / "jackknife.csv", index=False)
    print(j.round(4).to_string(index=False))

    print("\n--- lo mismo sacando el MEJOR par (¿el resultado es un solo par?) ---")
    cagrs = {c: lab.metricas((1 + R[c].fillna(0)).cumprod())["cagr"] for c in R.columns}
    mejor = max(cagrs, key=cagrs.get)
    m = lab.metricas(B.cartera_de_columnas(R, [c for c in R.columns if c != mejor]))
    print(f"  mejor par: {mejor} (CAGR propio {cagrs[mejor]:.2%})")
    print(f"  cartera sin el: CAGR {m['cagr']:.2%} | Sharpe {m['sharpe']:.2f} "
          f"(completa {base['cagr']:.2%} / {base['sharpe']:.2f})")

    print("\n--- top-5 pares fuera: ---")
    top5 = sorted(cagrs, key=cagrs.get, reverse=True)[:5]
    m5 = lab.metricas(B.cartera_de_columnas(R, [c for c in R.columns if c not in top5]))
    print(f"  sin {top5}")
    print(f"  CAGR {m5['cagr']:.2%} | Sharpe {m5['sharpe']:.2f}")


# ---------------------------------------------------------------------------
def ataque_e_contra_la_letra(curva):
    print("\n" + "=" * 100)
    print("ATAQUE E — la vara correcta para un market-neutral: la LETRA del Tesoro")
    print("=" * 100)
    ca = cash_diario(curva.index)
    c_cash = (1 + ca).cumprod()
    m, mc = lab.metricas(curva), lab.metricas(c_cash)
    print(f"\n  cartera de pares (efectivo al 0%): CAGR {m['cagr']:.2%} | vol {m['vol']:.2%}")
    print(f"  letra a 13 semanas:                CAGR {mc['cagr']:.2%} | vol ~0%")
    print(f"\n  El backtest asume el colateral al 0%. Un prime broker paga la tasa")
    print(f"  corta sobre el colateral, asi que el retorno REAL de la estrategia es")
    print(f"  aproximadamente letra + alfa:      {mc['cagr'] + m['cagr']:.2%}")
    print(f"\n  Pero entonces la comparacion tambien cambia: el alfa PURO —lo unico")
    print(f"  que la maquinaria produce— es {m['cagr']:.2%} anual con {m['vol']:.2%} de vol.")

    print("\n--- ¿cuanto capital hace falta para que el alfa pague la infraestructura? ---")
    print("    (VPS $72/anio, que es lo que cuesta el que ya corre el bot de cripto)")
    for cap in (10_000, 100_000, 1_000_000):
        alfa = cap * m["cagr"]
        print(f"  capital ${cap:>9,} -> alfa ${alfa:>9,.0f}/anio | "
              f"VPS $72 = {72/alfa:.1%} del alfa")
    print("\n  Ojo: para llegar al riesgo del 60/40 hay que apalancar ~4x, y eso a")
    print("  retail (Reg-T, bruto maximo 2x) no se puede. Con margen de cartera si,")
    print("  pero eso no lo da un broker por $10.000.")


# ---------------------------------------------------------------------------
def main():
    print("cargando la cartera de pares (config base, historia completa)...")
    _, tab_l, R_larga = B.cartera(pares.PARES, **BASE)
    _, tab, R = B.cartera(pares.PARES, desde=INI, **BASE)

    curva_larga = ataque_a_decaimiento(R_larga)
    curva = B.cartera_de_columnas(R, R.columns)
    ataque_b_neutralidad(curva)
    ataque_c_edge_por_trade(tab, curva)
    ataque_d_jackknife(R)
    ataque_e_contra_la_letra(curva)
    print("\nlisto.")


if __name__ == "__main__":
    main()
