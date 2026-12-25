"""
AFUERA / PARES — EL trade-off de la familia, medido.

La pregunta no es "¿el spread revierte?" sino "¿revierte a una velocidad que
deje plata despues de los costos?". Las dos puntas del problema:

  - Vida media LARGA -> el trade dura anios -> casi no hay operaciones -> el
    edge existe pero no hay negocio (el proyecto ya mato dos estrategias por
    "edge sin frecuencia").
  - Vida media CORTA -> muchas operaciones -> pero la amplitud del spread en
    ese plazo es chica y el costo de ida y vuelta se la come.

Entre las dos hay una ventana donde la cosa cierra. Este archivo mide si esa
ventana existe en los 40 pares, en vez de asumir que si.

Tres mediciones:
  1. Vida media del spread CRUDO y del spread DESMEDIADO (que es lo que se opera
     de verdad: el z-score rodante saca la deriva lenta).
  2. Duracion real de los trades y amplitud capturada.
  3. La relacion entre vida media y rentabilidad a lo ancho de los 40 pares. Si
     no hay relacion, la reversion medida no es la que se cobra.

Correr:  .venv/Scripts/python.exe afuera/agentes/pares/tradeoff.py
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

warnings.filterwarnings("ignore")
AQUI = Path(__file__).resolve().parent
pd.set_option("display.width", 240, "display.max_columns", 60)

INI = "2002-07-31"
W_Z = 60


def duracion_trades(pos: pd.Series):
    """Lista de duraciones (en ruedas) de cada posicion cerrada."""
    p = pos.fillna(0.0).values
    dur, largo = [], 0
    for i in range(len(p)):
        if p[i] != 0:
            largo += 1
            if i + 1 == len(p) or p[i + 1] != p[i]:
                dur.append(largo)
                largo = 0
    return dur


def main():
    filas = []
    for a, b, fam, _ in pares.PARES:
        curva, pos, st = B.backtest_par(a, b, w_z=W_Z, entrada=2.0, salida=0.5,
                                        desde=INI)
        if curva is None:
            continue
        px = B.precios(a, b)
        px = px.loc[px.index >= pd.Timestamp(INI)]
        s = pares.log_ratio(px[a], px[b])
        # lo que se opera de verdad: la desviacion contra la media rodante
        desmediado = s - s.rolling(W_Z).mean()

        dur = duracion_trades(pos)
        m = lab.metricas(curva)
        ret_total = float(curva.iloc[-1] - 1.0)
        n = st["trades"]
        filas.append({
            "par": f"{a}/{b}", "familia": fam,
            "hl_crudo": pares.half_life(s),
            "hl_desmediado": pares.half_life(desmediado.dropna()),
            "vol_spread": float(s.diff().std() * np.sqrt(252)),
            "trades": n, "trades_mes": st["trades_mes"],
            "dias_medios_por_trade": float(np.mean(dur)) if dur else np.nan,
            "dias_mediana": float(np.median(dur)) if dur else np.nan,
            "ret_por_trade": ret_total / n if n else np.nan,
            "cagr": m["cagr"], "sharpe": m["sharpe"], "max_dd": m["max_dd"],
        })
    df = pd.DataFrame(filas)
    df["costo_ida_vuelta"] = 2 * motor.COST_PER_SIDE
    df["margen_bruto_trade"] = df["ret_por_trade"] + df["costo_ida_vuelta"]
    df["costo_%_del_bruto"] = df["costo_ida_vuelta"] / df["margen_bruto_trade"]
    df.to_csv(AQUI / "tradeoff.csv", index=False)

    print("=" * 110)
    print("EL TRADE-OFF DE LA FAMILIA, MEDIDO (config z60 e2,0 s0,5, desde 2002)")
    print("=" * 110)
    cols = ["par", "familia", "hl_crudo", "hl_desmediado", "vol_spread",
            "trades_mes", "dias_medios_por_trade", "ret_por_trade",
            "margen_bruto_trade", "cagr", "sharpe"]
    print(df[cols].sort_values("hl_desmediado").round(4).to_string(index=False))

    print("\n--- las dos vidas medias ---")
    hc = df["hl_crudo"].replace(np.inf, np.nan).dropna()
    hd = df["hl_desmediado"].replace(np.inf, np.nan).dropna()
    print(f"  spread CRUDO:      mediana {hc.median():.0f} dias "
          f"({hc.median()/21:.1f} meses) | rango {hc.min():.0f}-{hc.max():.0f}")
    print(f"  spread DESMEDIADO: mediana {hd.median():.0f} dias "
          f"({hd.median()/21:.1f} meses) | rango {hd.min():.0f}-{hd.max():.0f}")
    print("\n  El desmediado es el que se opera: el z-score rodante de 60 dias ya")
    print("  le saca la deriva lenta al spread. Por eso revierte MUCHO mas rapido")
    print("  que el crudo — y por eso reportar solo el crudo seria injusto con la")
    print("  estrategia. Pero fijarse en cuanto se acorta: el z-score no descubre")
    print("  reversion, la FABRICA redefiniendo la media cada dia.")

    print("\n--- duracion real de los trades ---")
    print(f"  dias medios por trade: mediana entre pares {df['dias_medios_por_trade'].median():.0f}")
    print(f"  trades/mes por par:    mediana {df['trades_mes'].median():.2f}")
    print(f"  trades/mes de la cartera de 40: {df['trades_mes'].sum():.1f}")

    print("\n--- ¿el costo se come el margen? ---")
    v = df.dropna(subset=["margen_bruto_trade"])
    v = v[v["margen_bruto_trade"] > 0]
    print(f"  margen BRUTO por trade: mediana {v['margen_bruto_trade'].median():.3%}")
    print(f"  costo ida y vuelta:     {2*motor.COST_PER_SIDE:.3%}")
    print(f"  el costo es el {v['costo_%_del_bruto'].median():.0%} del margen bruto (mediana)")
    print(f"  pares donde el trade medio pierde: {(df['ret_por_trade']<0).sum()} de {len(df)}")

    print("\n--- LA PREGUNTA: ¿los pares que revierten mas rapido ganan mas? ---")
    d = df.replace([np.inf, -np.inf], np.nan).dropna(subset=["hl_desmediado", "cagr"])
    for col in ("hl_desmediado", "hl_crudo", "vol_spread", "trades_mes",
                "dias_medios_por_trade"):
        dd = df.replace([np.inf, -np.inf], np.nan).dropna(subset=[col, "cagr"])
        rho = dd[col].corr(dd["cagr"], method="spearman")
        rho_s = dd[col].corr(dd["sharpe"], method="spearman")
        print(f"  corr(rango) {col:24s} vs CAGR {rho:+.2f} | vs Sharpe {rho_s:+.2f}")
    print("\n  Si estas correlaciones son ~0, la vida media NO predice quien gana:")
    print("  el resultado de cada par es ruido, no la cosecha de su reversion.")

    print("\n--- ¿la ventana optima de cada par sigue a su vida media? ---")
    filas = []
    for _, r in df.iterrows():
        a, b = r["par"].split("/")
        mejor_w, mejor_s = None, -9
        for w in (20, 40, 60, 120, 250):
            c, _, _ = B.backtest_par(a, b, w_z=w, entrada=2.0, salida=0.5, desde=INI)
            if c is None:
                continue
            s = lab.metricas(c)["sharpe"]
            if np.isfinite(s) and s > mejor_s:
                mejor_s, mejor_w = s, w
        filas.append({"par": r["par"], "hl_desmediado": r["hl_desmediado"],
                      "w_optima": mejor_w, "sharpe_optimo": mejor_s})
    w = pd.DataFrame(filas).dropna()
    w.to_csv(AQUI / "ventana_optima.csv", index=False)
    rho = w["hl_desmediado"].corr(w["w_optima"], method="spearman")
    print(f"  corr(rango) vida media vs ventana optima: {rho:+.2f}")
    print("  La teoria dice que deberia ser fuertemente positiva (una ventana")
    print("  proporcional a la vida media). Si no lo es, el 'optimo' de cada par")
    print("  lo esta eligiendo el ruido.")
    print(w.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
