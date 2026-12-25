"""
Tests del motor y de la matematica de pares.

Existen por la lecccion mas cara del proyecto: un motor que se PARECE al
validado pero no lo es, miente sin avisar. Aca hay dos cosas nuevas respecto de
`afuera/lab.py` (el costo de shortear y la maquina de estados del z-score) y las
dos tienen que quedar ancladas.

Correr:  .venv/Scripts/python.exe afuera/agentes/pares/check_pares.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from afuera import lab
from afuera.agentes.pares import motor, pares

FALLOS = []


def check(nombre, cond, detalle=""):
    if cond:
        print(f"  OK   {nombre}")
    else:
        print(f"  FALLA {nombre}  {detalle}")
        FALLOS.append(nombre)


def datos_falsos(n=1200, seed=7):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2015-01-01", periods=n)
    a = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, n)))
    b = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.010, n)))
    return pd.DataFrame({"A": a, "B": b}, index=idx)


def main():
    print("\n== PARIDAD CON lab.simular ==")
    px = datos_falsos()
    w = pd.DataFrame({"A": 0.5, "B": -0.5}, index=px.index)

    c_lab, s_lab = lab.simular(px, w, cost_per_side=0.0005)
    c_mio, s_mio = motor.simular_ls(px, w, cost_per_side=0.0005, borrow_annual=0.0)
    dif = float(np.abs(c_lab.values - c_mio.values).max())
    check("borrow=0 reproduce lab.simular exactamente", dif < 1e-12, f"dif={dif:.2e}")
    check("mismo turnover", abs(s_lab["turnover"] - s_mio["turnover"]) < 1e-9)

    # long-only tambien tiene que dar igual (no hay nada corto que cobrar)
    wl = pd.DataFrame({"A": 0.6, "B": 0.4}, index=px.index)
    d2 = float(np.abs(lab.simular(px, wl)[0].values
                      - motor.simular_ls(px, wl, cost_per_side=lab.COST_PER_SIDE)[0].values).max())
    check("long-only: borrow no cobra nada", d2 < 1e-12, f"dif={d2:.2e}")

    print("\n== COSTO DE SHORTEAR ==")
    c0, _ = motor.simular_ls(px, w, cost_per_side=0.0, borrow_annual=0.0)
    c1, _ = motor.simular_ls(px, w, cost_per_side=0.0, borrow_annual=0.02)
    anios = (px.index[-1] - px.index[0]).days / 365.25
    drag = (c1.iloc[-1] / c0.iloc[-1]) ** (1 / anios) - 1
    # exposicion corta media 0,5 * 2% anual = ~1% anual de arrastre
    check("2% anual sobre 50% corto ~= -1% anual", -0.0115 < drag < -0.0085, f"drag={drag:.4%}")

    print("\n== MAQUINA DE ESTADOS ==")
    z = pd.Series([0, -2.5, -1.8, -0.2, 0.4, 2.5, 1.0, 0.1, 0, 0])
    p = motor.senal_zscore(z, entrada=2.0, salida=0.5)
    check("entra long cuando z<-2", p.iloc[1] == 1.0, str(list(p)))
    check("aguanta mientras |z|>salida", p.iloc[2] == 1.0)
    check("sale cuando |z|<=salida", p.iloc[3] == 0.0)
    check("entra short cuando z>+2", p.iloc[5] == -1.0)
    check("cuenta 2 trades", motor.contar_trades(p) == 2, str(motor.contar_trades(p)))

    # stop + bloqueo: sin bloqueo reentraria al dia siguiente
    z2 = pd.Series([0, -2.5, -3.2, -4.5, -4.4, -4.3, -0.2, -2.5])
    p2 = motor.senal_zscore(z2, entrada=2.0, salida=0.5, stop=4.0)
    check("el stop corta", p2.iloc[3] == 0.0, str(list(p2)))
    check("y NO reentra mientras |z| siga alto", p2.iloc[4] == 0.0 and p2.iloc[5] == 0.0)
    check("reentra recien tras volver a la banda", p2.iloc[7] == 1.0)

    print("\n== SIN LOOK-AHEAD ==")
    # cambiar el futuro no puede cambiar una senal del pasado
    zz = pd.Series(np.r_[np.linspace(-3, 3, 50), np.zeros(50)])
    base = motor.senal_zscore(zz, 2.0, 0.5)
    zz2 = zz.copy()
    zz2.iloc[60:] = -9.0
    alt = motor.senal_zscore(zz2, 2.0, 0.5)
    check("senal[:60] no cambia al alterar el futuro",
          bool((base.iloc[:60] == alt.iloc[:60]).all()))

    print("\n== ZSCORE Y BETA RODANTES ==")
    s = pd.Series(np.arange(300.0))
    zr = pares.zscore(s, 60)
    check("z rodante no usa el futuro (NaN en el arranque)", bool(zr.iloc[:59].isna().all()))
    pa, pb = px["A"], px["B"]
    b = pares.beta_rodante(pa, pb, 120)
    # beta de una serie contra si misma = 1
    b1 = pares.beta_rodante(pa, pa, 120).dropna()
    check("beta(A,A) == 1", bool(np.allclose(b1.values, 1.0)), f"{b1.iloc[0]:.6f}")
    check("beta rodante arranca con NaN", bool(b.iloc[:119].isna().all()))

    print("\n== ADF / HALF-LIFE (validacion contra proceso conocido) ==")
    rng = np.random.default_rng(3)
    # AR(1) con phi=0.95 -> half-life teorica = -ln2/ln(0.95) = 13.5 dias
    n = 4000
    x = np.zeros(n)
    for i in range(1, n):
        x[i] = 0.95 * x[i - 1] + rng.normal(0, 1)
    hl = pares.half_life(pd.Series(x))
    teorica = -np.log(2) / np.log(0.95)
    check(f"half-life de AR(1) phi=0,95 ~= {teorica:.1f}d", abs(hl - teorica) < 2.5, f"{hl:.2f}")
    t_est = pares.adf(pd.Series(x))
    check("ADF rechaza raiz unitaria en AR(1) estacionario", t_est < -3.43, f"t={t_est:.2f}")

    # Sobre un paseo aleatorio el ADF tiene que rechazar ~5% de las veces al 5%,
    # no "nunca": rechazar una vez es lo esperado, no un bug. Lo que se testea es
    # el TAMANO empirico del test sobre muchas realizaciones — un solo sorteo no
    # dice nada y ademas fallo la primera vez con t=-3,28 por puro azar.
    ts = np.array([pares.adf(pd.Series(np.cumsum(rng.normal(0, 1, 2000))))
                   for _ in range(200)])
    tasa = float((ts < -2.86).mean())
    check("ADF: tasa de rechazo sobre paseos aleatorios ~5%", 0.01 < tasa < 0.12, f"{tasa:.1%}")
    check("ADF: percentil 5 empirico cerca del valor critico -2,86",
          -3.2 < np.percentile(ts, 5) < -2.5, f"{np.percentile(ts, 5):.2f}")
    hls = np.array([pares.half_life(pd.Series(np.cumsum(rng.normal(0, 1, 2000))))
                    for _ in range(100)])
    check("half-life de paseos aleatorios: mediana enorme",
          float(np.median(hls[np.isfinite(hls)])) > 150 or not np.isfinite(hls).all(),
          f"mediana={np.median(hls[np.isfinite(hls)]):.0f}")

    print("\n== PESOS: BRUTA 1,0 Y NETA 0,0 ==")
    pos = pd.Series([1.0, -1.0, 0.0])
    hg = pd.Series([1.0, 2.0, 1.0])
    W = motor.pesos_de_senal(pos, hg, "A", "B", ["A", "B"])
    check("exposicion bruta = 1 con posicion",
          bool(np.allclose(W.abs().sum(axis=1).values, [1.0, 1.0, 0.0])), str(W.values))
    check("hedge 1:1 da neta 0", abs(W.iloc[0].sum()) < 1e-12)
    check("hedge 2:1 respeta la proporcion",
          abs(abs(W.iloc[1]["B"] / W.iloc[1]["A"]) - 2.0) < 1e-12)

    print(f"\n{'TODO OK' if not FALLOS else 'FALLARON: ' + ', '.join(FALLOS)}")
    return 1 if FALLOS else 0


if __name__ == "__main__":
    sys.exit(main())
