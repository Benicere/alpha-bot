"""
PATIO DE RECREO — corre todo el catalogo y escribe el ranking.

Dos universos:
  LIMPIO (BTC+ETH): cero sesgo de supervivencia. Lo que sale de aca es creible.
  AMPLIO (36 pares): mas oportunidades, pero con el asterisco de que las
  monedas que murieron no estan en los datos.

Uso: .venv/Scripts/python.exe patio_de_recreo/correr_todo.py
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

warnings.filterwarnings("ignore")

import estrategias as E
from lab import LIMPIO, datos, evaluar

HERE = Path(__file__).resolve().parent
VOL_TARGETS = [None, 0.20, 0.30, 0.40]


def correr():
    d = datos("1D")
    close_all = d["close"]
    close_lim = close_all[LIMPIO].dropna(how="all")
    fund = d["funding"]
    res = []

    def add(nombre, close, w, **kw):
        try:
            r = evaluar(nombre, close, w, **kw)
            r.pop("_curve", None)
            res.append(r)
        except Exception as ex:
            print(f"   x {nombre}: {ex}")

    print("=" * 70)
    print("UNIVERSO LIMPIO (BTC + ETH) — sin sesgo de supervivencia")
    print("=" * 70)
    add("[limpio] hold BTC+ETH", close_lim, E.hold(close_lim))
    for vt in VOL_TARGETS:
        tag = f"vt{int(vt*100)}" if vt else "sin_vt"
        add(f"[limpio] hold + {tag}", close_lim, E.hold(close_lim), vol_target=vt)
        for lb in (20, 50, 100, 200):
            add(f"[limpio] trend{lb} + {tag}", close_lim,
                E.trend(close_lim, lb), vol_target=vt)
        add(f"[limpio] trend_multi + {tag}", close_lim,
            E.trend_multi(close_lim), vol_target=vt)
        add(f"[limpio] trend_multi LS + {tag}", close_lim,
            E.trend_multi(close_lim, largo_solo=False), vol_target=vt)
        add(f"[limpio] breakout50 + {tag}", close_lim,
            E.breakout(close_lim, 50), vol_target=vt)
    add("[limpio] pair BTC/ETH z1.5", close_lim,
        E.pair_spread(close_lim, LIMPIO[0], LIMPIO[1], 30, 1.5))
    add("[limpio] pair BTC/ETH z2.0", close_lim,
        E.pair_spread(close_lim, LIMPIO[0], LIMPIO[1], 60, 2.0))

    print("=" * 70)
    print("UNIVERSO AMPLIO (36 pares) — con asterisco de supervivencia")
    print("=" * 70)
    add("[amplio] hold equal-weight", close_all, E.hold(close_all))
    for vt in (None, 0.30, 0.40):
        tag = f"vt{int(vt*100)}" if vt else "sin_vt"
        add(f"[amplio] hold + {tag}", close_all, E.hold(close_all), vol_target=vt)
        for lb in (50, 100, 200):
            add(f"[amplio] trend{lb} + {tag}", close_all,
                E.trend(close_all, lb), vol_target=vt)
        add(f"[amplio] trend_multi + {tag}", close_all,
            E.trend_multi(close_all), vol_target=vt)
        for k in (5, 8):
            add(f"[amplio] momXS lb30 k{k} LS + {tag}", close_all,
                E.momentum_xs(close_all, 30, k, False), vol_target=vt)
            add(f"[amplio] revXS lb3 k{k} LS + {tag}", close_all,
                E.reversal_xs(close_all, 3, k, False), vol_target=vt)
            add(f"[amplio] revXS lb7 k{k} LS + {tag}", close_all,
                E.reversal_xs(close_all, 7, k, False), vol_target=vt)
            add(f"[amplio] fundXS lb30 k{k} + {tag}", close_all,
                E.funding_xs(close_all, fund, 30, k, -1), vol_target=vt)
            add(f"[amplio] fundXS+ lb30 k{k} + {tag}", close_all,
                E.funding_xs(close_all, fund, 30, k, +1), vol_target=vt)
        add(f"[amplio] trend+funding + {tag}", close_all,
            E.trend_mas_funding(close_all, fund), vol_target=vt)

    df = pd.DataFrame(res)
    df.to_csv(HERE / "resultados_todos.csv", index=False)

    cols = ["estrategia", "cagr", "mensual", "sharpe", "max_dd", "calmar",
            "meses_pos", "cagr_2020_22", "cagr_2023_26", "cagr_costo_x3",
            "p_year_neg", "p_ruina50"]
    fmt = {c: "{:.1%}".format for c in
           ["cagr", "mensual", "max_dd", "meses_pos", "cagr_2020_22",
            "cagr_2023_26", "cagr_costo_x3", "p_year_neg", "p_ruina50"]}
    fmt.update({"sharpe": "{:.2f}".format, "calmar": "{:.2f}".format})

    print("\n" + "=" * 70)
    print("TOP 20 POR CALMAR (retorno / peor caida) — la vara que importa")
    print("=" * 70)
    top = df.sort_values("calmar", ascending=False).head(20)
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(top[cols].to_string(index=False, formatters=fmt))

    print("\n" + "=" * 70)
    print("SOBREVIVIENTES: Calmar>=0.5, MaxDD<=35%, ambos splits>0, aguanta x3")
    print("=" * 70)
    viv = df[(df["calmar"] >= 0.5) & (df["max_dd"] >= -0.35) &
             (df["cagr_2020_22"] > 0) & (df["cagr_2023_26"] > 0) &
             (df["cagr_costo_x3"] > 0)]
    print(f"{len(viv)} de {len(df)}")
    if len(viv):
        with pd.option_context("display.width", 250, "display.max_columns", 30):
            print(viv.sort_values("calmar", ascending=False)[cols].to_string(
                index=False, formatters=fmt))
    print(f"\nCSV completo -> {HERE / 'resultados_todos.csv'}")
    return df


if __name__ == "__main__":
    correr()
