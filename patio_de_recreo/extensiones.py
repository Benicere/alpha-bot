"""
PATIO DE RECREO — tres preguntas que quedaron abiertas tras el interrogatorio.

  A) ¿Mejora con mas activos? BTC+ETH es el universo sin sesgo. Agregar los
     grandes que existen desde 2020 mete algo de sesgo (podrian haber muerto)
     pero mucho menos que el universo completo de 36.
  B) ¿Y si se combina con el carry? El carry da ~8% sin riesgo direccional; el
     trend da ~25% con riesgo. Mezclarlos deberia mejorar el Calmar.
  C) El anio por anio completo, que es lo que decide si esto es real.

Uso: .venv/Scripts/python.exe patio_de_recreo/extensiones.py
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
from lab import LIMPIO, datos, metricas, simular
from src.trend import core

HERE = Path(__file__).resolve().parent

# Fuente unica de la config elegida: el core del bot (Mandamiento 1).
LB, VT = core.MA_WINDOW, core.VOL_TARGET
# Grandes con historia desde 2020: no son inmunes al sesgo, pero un top-10 de
# 2020 que siga vivo en 2026 no es lo mismo que una shitcoin rescatada del olvido.
GRANDES = ["BTC/USDT:USDT", "ETH/USDT:USDT", "BNB/USDT:USDT", "XRP/USDT:USDT",
           "LTC/USDT:USDT", "ADA/USDT:USDT", "LINK/USDT:USDT", "DOT/USDT:USDT"]


def linea(t):
    print("\n" + "=" * 74); print(t); print("=" * 74)


def main():
    d = datos("1D")
    close_all = d["close"]

    # ------------------------------------------------------ C) anio por anio
    linea(f"C) ANIO POR ANIO (BTC+ETH, MA{LB} + vol target {VT:.0%})")
    cl = close_all[LIMPIO].dropna(how="all")
    cur, _ = simular(cl, E.trend(cl, LB), vol_target=VT)
    hold, _ = simular(cl, E.hold(cl))
    t = pd.DataFrame({"estrategia": cur.resample("YE").last().pct_change(),
                      "comprar_y_esperar": hold.resample("YE").last().pct_change()}).dropna()
    t.index = t.index.year
    print(t.to_string(formatters={c: "{:+.1%}".format for c in t.columns}))

    # ---------------------------------------------------------- A) universos
    linea("A) ¿MEJORA CON MAS ACTIVOS?")
    rows = []
    for nom, cols in [("BTC+ETH (sin sesgo)", LIMPIO),
                      ("8 grandes de 2020", [c for c in GRANDES if c in close_all.columns]),
                      ("36 pares (con sesgo)", list(close_all.columns))]:
        cc = close_all[cols].dropna(how="all")
        for lb in (100, 200):
            for vt in (0.20, 0.30):
                m = metricas(simular(cc, E.trend(cc, lb), vol_target=vt)[0])
                rows.append({"universo": nom, "n": len(cols), "lb": lb, "vt": vt,
                             **{k: m[k] for k in ("cagr", "mensual", "sharpe",
                                                  "max_dd", "calmar", "meses_pos")}})
    u = pd.DataFrame(rows)
    u.to_csv(HERE / "universos.csv", index=False)
    print(u.to_string(index=False, formatters={
        "cagr": "{:.1%}".format, "mensual": "{:.2%}".format, "sharpe": "{:.2f}".format,
        "max_dd": "{:.1%}".format, "calmar": "{:.2f}".format, "meses_pos": "{:.0%}".format,
        "vt": "{:.0%}".format}))

    # -------------------------------------------------------- B) mezcla
    linea("B) TREND + CARRY: ¿la mezcla mejora el conjunto?")
    # carry como serie de retorno diario constante equivalente (8% anual, el
    # numero honesto del addendum del EXP-03, sin riesgo direccional)
    best_cols = [c for c in GRANDES if c in close_all.columns]
    cc = close_all[best_cols].dropna(how="all")
    trend_curve, _ = simular(cc, E.trend(cc, LB), vol_target=VT)
    tr = trend_curve.pct_change().fillna(0.0)
    carry_diario = (1 + 0.0795) ** (1 / 365) - 1

    print(f"{'mezcla':<22}{'CAGR':>8}{'mensual':>9}{'Sharpe':>8}{'MaxDD':>9}{'Calmar':>8}")
    for peso in (0.0, 0.25, 0.5, 0.75, 1.0):
        mix = peso * tr + (1 - peso) * carry_diario
        cur_mix = (1 + mix).cumprod()
        m = metricas(cur_mix)
        etq = f"{peso:.0%} trend/{1-peso:.0%} carry"
        print(f"{etq:<22}{m['cagr']:>8.1%}{m['mensual']:>9.2%}{m['sharpe']:>8.2f}"
              f"{m['max_dd']:>9.1%}{m['calmar']:>8.2f}")

    # ------------------------------------------------- veredicto de capacidad
    linea("CAPACIDAD: ¿aguanta capital? (impacto de mercado)")
    print(f"{'capital':>12}{'CAGR':>9}{'MaxDD':>9}{'vs $10k':>9}")
    ref = None
    for cap in (1_000, 10_000, 100_000, 1_000_000, 10_000_000):
        m = metricas(simular(cl, E.trend(cl, LB), vol_target=VT,
                             capital=cap, usd_vol=d["usd_vol"][LIMPIO])[0])
        if cap == 10_000:
            ref = m["cagr"]
        print(f"${cap:>11,}{m['cagr']:>9.1%}{m['max_dd']:>9.1%}"
              f"{(m['cagr']/ref if ref else 1):>9.0%}")


if __name__ == "__main__":
    main()
