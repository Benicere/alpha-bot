"""
PATIO DE RECREO — el interrogatorio de la ganadora.

Un backtest lindo no prueba nada. Aca se le busca la falla a la mejor candidata
(trend sobre media movil + vol targeting, en BTC+ETH) con todo lo que el
proyecto aprendio a preguntar en 14 meses:

  1. Anio por anio: ¿de donde sale el retorno? ¿o son 2 anios buenos y 4 secos?
  2. Vecindad del parametro: ¿es una meseta o un pico de ruido?
  3. Walk-forward sin look-ahead: elegir el parametro con el pasado y medir en
     el futuro que todavia no vio.
  4. ¿Aporta sobre comprar y esperar, o solo esta replicando a BTC?
  5. ¿Depende de un activo? (solo BTC / solo ETH)
  6. Costo de oportunidad: cuando esta en cash, ¿el resultado sigue en pie?
  7. Sensibilidad a la ejecucion: retrasar la orden 1 dia (el mundo real llega tarde).

Uso: .venv/Scripts/python.exe patio_de_recreo/verificar_ganadora.py
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
warnings.filterwarnings("ignore")

import estrategias as E
from lab import LIMPIO, bootstrap, datos, metricas, simular
from src.trend import core

HERE = Path(__file__).resolve().parent

# La config que se verifica sale del CORE DEL BOT, no de una copia local.
# Si estuviera repetida aca, cambiar el parametro en el bot dejaria a este
# script midiendo la estrategia vieja sin que nadie se entere — que es
# exactamente como el carry termino corriendo otra cosa (Mandamiento 1).
LB, VT = core.MA_WINDOW, core.VOL_TARGET


def linea(t):
    print("\n" + "=" * 74); print(t); print("=" * 74)


def main():
    d = datos("1D")
    close = d["close"][LIMPIO].dropna(how="all")
    w = E.trend(close, LB)
    curve, _ = simular(close, w, vol_target=VT)
    m = metricas(curve)
    print(f"CANDIDATA: trend MA{LB} + vol target {VT:.0%}, universo BTC+ETH")
    print(f"  CAGR {m['cagr']:.1%} | mensual {m['mensual']:.2%} | Sharpe {m['sharpe']:.2f} "
          f"| MaxDD {m['max_dd']:.1%} | Calmar {m['calmar']:.2f}")

    # ---------------------------------------------------------- 1) por anio
    linea("1) ANIO POR ANIO — ¿de donde sale la plata?")
    hold, _ = simular(close, E.hold(close))
    ya = curve.resample("YE").last().pct_change().dropna()
    yh = hold.resample("YE").last().pct_change().dropna()
    tab = pd.DataFrame({"estrategia": ya, "comprar_y_esperar": yh})
    tab.index = tab.index.year
    print(tab.to_string(formatters={c: "{:+.1%}".format for c in tab.columns}))
    print(f"\n  anios positivos: {(ya > 0).sum()}/{len(ya)} | "
          f"peor anio: {ya.min():+.1%} | mejor: {ya.max():+.1%}")

    # ------------------------------------------------------- 2) vecindad
    linea("2) VECINDAD DEL PARAMETRO — ¿meseta o pico de ruido?")
    rows = []
    for lb in (50, 75, 100, 125, 150, 175, 200, 225, 250, 300):
        for vt in (0.20, 0.25, 0.30, 0.35, 0.40):
            mm = metricas(simular(close, E.trend(close, lb), vol_target=vt)[0])
            rows.append({"lb": lb, "vt": vt, "cagr": mm["cagr"],
                         "calmar": mm["calmar"], "max_dd": mm["max_dd"]})
    v = pd.DataFrame(rows)
    piv = v.pivot(index="lb", columns="vt", values="cagr")
    print("CAGR por lookback (filas) x vol target (columnas):")
    print(piv.to_string(float_format=lambda x: f"{x:.1%}"))
    print(f"\n  CAGR: min {v['cagr'].min():.1%} | mediana {v['cagr'].median():.1%} "
          f"| max {v['cagr'].max():.1%}")
    print(f"  configs con CAGR>20% y MaxDD<=35%: "
          f"{((v['cagr'] > 0.20) & (v['max_dd'] >= -0.35)).sum()}/{len(v)}")
    v.to_csv(HERE / "vecindad.csv", index=False)

    # --------------------------------------------------- 3) walk-forward
    linea("3) WALK-FORWARD — elegir con el pasado, medir en el futuro")
    LBS = [50, 100, 150, 200, 250]; VTS = [0.20, 0.30, 0.40]
    train_d, test_d = 365, 180
    out, start = [], 0
    n = len(close)
    while start + train_d + test_d <= n:
        tr = close.iloc[start:start + train_d]
        te = close.iloc[start + train_d - 300:start + train_d + test_d]
        best, bs = None, -9e9
        for lb in LBS:
            for vt in VTS:
                mm = metricas(simular(tr, E.trend(tr, lb), vol_target=vt)[0])
                sc = mm["calmar"] if mm["calmar"] == mm["calmar"] else -9e9
                if sc > bs:
                    bs, best = sc, (lb, vt)
        cte, _ = simular(te, E.trend(te, best[0]), vol_target=best[1])
        cte = cte.iloc[300:]
        ret = cte.iloc[-1] / cte.iloc[0] - 1 if len(cte) > 2 else np.nan
        out.append({"test_desde": te.index[300].date(), "test_hasta": te.index[-1].date(),
                    "lb_elegido": best[0], "vt_elegido": best[1], "retorno_oos": ret})
        start += test_d
    wf = pd.DataFrame(out)
    wf.to_csv(HERE / "walkforward_ganadora.csv", index=False)
    print(wf.to_string(index=False, formatters={"retorno_oos": "{:+.1%}".format}))
    pos = (wf["retorno_oos"] > 0).mean()
    print(f"\n  ventanas positivas: {(wf['retorno_oos'] > 0).sum()}/{len(wf)} = {pos:.0%}")
    print(f"  retorno OOS mediano por ventana (6 meses): {wf['retorno_oos'].median():+.1%}")
    comp = float(np.prod(1 + wf['retorno_oos'].dropna()))
    anos = len(wf) * test_d / 365
    print(f"  compuesto de TODAS las ventanas OOS: {comp:.2f}x en {anos:.1f} anios "
          f"= {comp**(1/anos)-1:+.1%} anual")

    # ------------------------------------------------ 4) vs comprar y esperar
    linea("4) ¿APORTA SOBRE COMPRAR Y ESPERAR?")
    mh = metricas(hold)
    print(f"  comprar y esperar : CAGR {mh['cagr']:>6.1%} | MaxDD {mh['max_dd']:>7.1%} "
          f"| Sharpe {mh['sharpe']:.2f} | Calmar {mh['calmar']:.2f}")
    print(f"  la estrategia     : CAGR {m['cagr']:>6.1%} | MaxDD {m['max_dd']:>7.1%} "
          f"| Sharpe {m['sharpe']:.2f} | Calmar {m['calmar']:.2f}")
    print(f"\n  => {'MISMO retorno' if abs(m['cagr']-mh['cagr'])<0.08 else 'retorno distinto'}, "
          f"pero el drawdown pasa de {mh['max_dd']:.0%} a {m['max_dd']:.0%} "
          f"({abs(m['max_dd']/mh['max_dd']):.0%} del original)")

    # -------------------------------------------------- 5) por activo
    linea("5) ¿DEPENDE DE UN SOLO ACTIVO?")
    for nom, cols in [("solo BTC", [LIMPIO[0]]), ("solo ETH", [LIMPIO[1]]),
                      ("BTC+ETH", LIMPIO)]:
        cc = d["close"][cols].dropna(how="all")
        mm = metricas(simular(cc, E.trend(cc, LB), vol_target=VT)[0])
        print(f"  {nom:9} CAGR {mm['cagr']:>6.1%} | MaxDD {mm['max_dd']:>7.1%} "
              f"| Sharpe {mm['sharpe']:.2f} | Calmar {mm['calmar']:.2f}")

    # ------------------------------------------- 6) ejecucion tardia
    linea("6) SI LA ORDEN LLEGA TARDE (retraso de 1 y 2 dias)")
    for lag in (0, 1, 2):
        wl = E.trend(close, LB).shift(lag).fillna(0.0)
        mm = metricas(simular(close, wl, vol_target=VT)[0])
        print(f"  retraso {lag}d: CAGR {mm['cagr']:>6.1%} | MaxDD {mm['max_dd']:>7.1%} "
              f"| Calmar {mm['calmar']:.2f}")

    # ------------------------------------------- 7) stress final
    linea("7) STRESS: costos, bootstrap, tiempo fuera del mercado")
    for cm in (1, 2, 3, 5):
        mm = metricas(simular(close, w, vol_target=VT, cost_mult=cm)[0])
        print(f"  costos x{cm}: CAGR {mm['cagr']:>6.1%} | Calmar {mm['calmar']:.2f}")
    bs = bootstrap(curve, n_runs=5000)
    print("\n  bootstrap 5.000 anios sinteticos:")
    print(f"    MaxDD P90: {bs['dd_p90']:.1%} | retorno P5: {bs['ret_p5']:+.1%} | "
          f"mediano: {bs['ret_p50']:+.1%}")
    print(f"    P(anio negativo): {bs['p_year_neg']:.1%} | P(perder la mitad): {bs['p_ruina50']:.1%}")
    expo = (E.trend(close, LB).abs().sum(axis=1) > 0).mean()
    print(f"\n  tiempo con posicion abierta: {expo:.0%} (el resto en cash, sin rendir nada)")

    curve.to_csv(HERE / "curva_ganadora.csv")
    print(f"\nCurva -> {HERE / 'curva_ganadora.csv'}")


if __name__ == "__main__":
    main()
