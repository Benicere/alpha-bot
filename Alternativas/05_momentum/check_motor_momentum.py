"""Tests de sanidad del motor de ALT-05. Si esto falla, cualquier resultado
del backtest es ruido. Cubre: buy&hold, no-look-ahead, costos, drift, metricas.

Nota: el primer dia nunca esta invertido (la posicion se abre al cierre de la
barra 1 y captura desde la barra 2), por eso las comparaciones toleran una barra.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("d:/Proyectos_Codigo/TradingBots/alpha_bot")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "Alternativas/05_momentum"))

from backtest_momentum import COST_PER_SIDE, metrics, simulate

fails = []


def check(name, cond, extra=""):
    print(f"  {'OK  ' if cond else 'FAIL'}  {name} {extra}")
    if not cond:
        fails.append(name)


idx = pd.date_range("2021-01-01", periods=200, freq="D", tz="UTC")

# --- 1. Buy & hold de un activo --------------------------------------------
print("\n1) Buy & hold de un solo activo")
px = pd.DataFrame({"A": np.linspace(100, 200, 200)}, index=idx)
tw = pd.DataFrame({"A": np.ones(200)}, index=idx)
curve, st = simulate(px, tw, rebalance_d=1, cost_mult=0.0)
# esperado: captura desde la barra 2 (la barra 1 la usa para abrir)
esperado = px["A"].iloc[-1] / px["A"].iloc[1]
check("replica el retorno del activo desde la barra 2",
      abs(curve.iloc[-1] - esperado) < 1e-9, f"({curve.iloc[-1]:.6f} vs {esperado:.6f})")
check("turnover ~1 (una sola apertura)", abs(st["turnover_total"] - 1.0) < 0.01,
      f"(turnover={st['turnover_total']:.4f})")

# --- 2. NO look-ahead (el test que mas importa) -----------------------------
print("\n2) No look-ahead")
rng = np.random.default_rng(7)
r = rng.normal(0, 0.02, 200)
p = 100 * np.cumprod(1 + r)
px2 = pd.DataFrame({"A": p}, index=idx)

# (a) senal ORACULO legitima para este motor: en la fila t, el signo de r[t+1].
#     Si el motor aplica los pesos de t al retorno de t+1 (correcto), gana casi
#     siempre. Sirve para confirmar el CABLEADO temporal.
tw_oracle = pd.DataFrame({"A": np.sign(np.append(r[1:], 0.0))}, index=idx)
sub_o = (simulate(px2, tw_oracle, 1, 0.0)[0].pct_change().dropna() > 0).mean()
check("oraculo de t+1 gana casi siempre (pesos de t -> retorno t+1)",
      sub_o > 0.95, f"({sub_o:.1%})")

# (b) EL TEST QUE DETECTA LOOK-AHEAD: senal que usa el retorno del MISMO dia t
#     (informacion ya disponible al cierre de t, nada del futuro). Si el motor
#     la aplicara al retorno de t, ganaria siempre = look-ahead. Debe ser azar.
tw_same = pd.DataFrame({"A": np.sign(r)}, index=idx)
sub_s = (simulate(px2, tw_same, 1, 0.0)[0].pct_change().dropna() > 0).mean()
check("senal del mismo dia da ~azar (NO hay look-ahead)",
      0.35 < sub_s < 0.65, f"({sub_s:.1%} — con look-ahead seria ~100%)")

# --- 3. Costos --------------------------------------------------------------
print("\n3) Costos")
px3 = pd.DataFrame({"A": np.full(200, 100.0), "B": np.full(200, 100.0)}, index=idx)
flip = np.zeros((200, 2))
flip[::2] = [1.0, 0.0]
flip[1::2] = [0.0, 1.0]
tw3 = pd.DataFrame(flip, index=idx, columns=["A", "B"])
c_free, _ = simulate(px3, tw3, 1, cost_mult=0.0)
c_cost, s_cost = simulate(px3, tw3, 1, cost_mult=1.0)
check("sin costos y precio plano, equity intacto", abs(c_free.iloc[-1] - 1.0) < 1e-12,
      f"({c_free.iloc[-1]:.10f})")
# log(equity) ~ -turnover_total * rate (exacto a primer orden)
aprox = -s_cost["turnover_total"] * COST_PER_SIDE
check("el costo total coincide con el turnover acumulado",
      abs(np.log(c_cost.iloc[-1]) - aprox) < 5e-4,
      f"(ln={np.log(c_cost.iloc[-1]):.6f} vs {aprox:.6f}, turnover={s_cost['turnover_total']:.0f})")
check("costo x3 duele ~3 veces mas",
      abs(np.log(simulate(px3, tw3, 1, 3.0)[0].iloc[-1]) / np.log(c_cost.iloc[-1]) - 3) < 0.05)

# --- 4. Drift entre rebalanceos ---------------------------------------------
print("\n4) Drift de pesos entre rebalanceos")
px4 = pd.DataFrame({"A": np.linspace(100, 400, 200), "B": np.full(200, 100.0)}, index=idx)
tw4 = pd.DataFrame({"A": np.full(200, 0.5), "B": np.full(200, 0.5)}, index=idx)
c_diario, s_d = simulate(px4, tw4, 1, cost_mult=1.0)
c_mensual, s_m = simulate(px4, tw4, 30, cost_mult=1.0)
# sin costos, para aislar el TIMING del arranque del costo del 2do rebalanceo
c_d0, _ = simulate(px4, tw4, 1, cost_mult=0.0)
c_m0, _ = simulate(px4, tw4, 30, cost_mult=0.0)
check("ambas frecuencias arrancan invertidas en la barra 1 (fix del off-by-one)",
      abs(c_d0.iloc[2] - c_m0.iloc[2]) < 1e-12,
      f"({c_d0.iloc[2]:.10f} vs {c_m0.iloc[2]:.10f})")
check("rebalanceo diario paga mas costos",
      s_d["turnover_total"] > s_m["turnover_total"],
      f"({s_d['turnover_total']:.2f} vs {s_m['turnover_total']:.2f})")
check("dejar correr al ganador rinde mas que recortarlo (en tendencia)",
      c_mensual.iloc[-1] > c_diario.iloc[-1],
      f"({c_mensual.iloc[-1]:.4f} vs {c_diario.iloc[-1]:.4f})")

# --- 5. Metricas ------------------------------------------------------------
print("\n5) Metricas")
di = pd.date_range("2021-01-01", periods=366, freq="D", tz="UTC")
m = metrics(pd.Series(np.ones(366), index=di))
check("curva plana -> CAGR 0", abs(m["cagr"]) < 1e-9)
check("curva plana -> MaxDD 0", abs(m["max_dd"]) < 1e-12)
m2 = metrics(pd.Series(np.linspace(1, 2, 366), index=di))
check("duplicar en 1 anio -> CAGR ~100%", abs(m2["cagr"] - 1.0) < 0.02, f"({m2['cagr']:.1%})")
m3 = metrics(pd.Series(np.concatenate([np.linspace(1, 2, 183), np.linspace(2, 1.0, 183)]), index=di))
check("MaxDD detecta la caida del 50%", abs(m3["max_dd"] + 0.5) < 0.01, f"({m3['max_dd']:.1%})")

# --- 6. Sanity de las senales (sin look-ahead en el calculo de momentum) ----
print("\n6) Senales")
sys.path.insert(0, str(ROOT / "Alternativas/05_momentum"))
from backtest_momentum import weights_crosssec, weights_timeseries

sube = pd.DataFrame({"A": np.linspace(100, 200, 100), "B": np.linspace(200, 100, 100)},
                    index=pd.date_range("2021-01-01", periods=100, freq="D", tz="UTC"))
w_ts = weights_timeseries(sube, 7, "long_short", "equal")
check("time-series: long al que sube, short al que baja",
      w_ts["A"].iloc[-1] > 0 and w_ts["B"].iloc[-1] < 0,
      f"(A={w_ts['A'].iloc[-1]:.2f}, B={w_ts['B'].iloc[-1]:.2f})")
check("exposicion bruta normalizada a 1", abs(w_ts.abs().sum(axis=1).iloc[-1] - 1.0) < 1e-9)
w_cs = weights_crosssec(sube, 7, 1, "long_short")
check("cross-sectional: long el mejor, short el peor",
      w_cs["A"].iloc[-1] > 0 and w_cs["B"].iloc[-1] < 0,
      f"(A={w_cs['A'].iloc[-1]:.2f}, B={w_cs['B'].iloc[-1]:.2f})")
check("primeras filas sin senal (lookback incompleto)",
      abs(w_ts.iloc[5].abs().sum()) < 1e-12)

print(f"\n{'=' * 60}")
print("TODOS OK" if not fails else f"FALLARON {len(fails)}: {fails}")
sys.exit(1 if fails else 0)
