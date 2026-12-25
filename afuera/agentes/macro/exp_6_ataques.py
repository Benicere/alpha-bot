"""
MACRO / TEST 6 - los ataques al otro sobreviviente: el spread de credito.

Del grid del test 3 salio una sola configuracion con ventaja positiva contra el
60/40 a igual riesgo en los TRES sub-periodos: LQD/IEF con media movil de 126
dias, conmutando entre SPY y IEF. +2,79pp de CAGR y Sharpe 1,00 contra 0,78.

Fue 1 de 40. Con 40 intentos y un umbral de "positiva en 3 de 3", que salga una
es exactamente lo que se espera del azar. Pasar el criterio propio no es
evidencia cuando uno mismo escribio el criterio: `REGISTRO.md` lo dejo por
escrito despues de que el momentum transversal cumpliera los seis criterios
firmados y muriera igual en los ataques.

Los ataques, decididos ANTES de mirar sus resultados:

  A. **Pico o meseta.** La ventana de la media movil, de 20 a 300 dias.
  B. **Permutacion.** 2.000 senales falsas con la misma estructura temporal.
  C. **Es la senal o es la mezcla?** El interruptor pasa ~62% del tiempo en
     acciones. Contra la mezcla FIJA equivalente, que no necesita ninguna senal.
  D. **Costos al triple.**
  E. **Ruina** (bootstrap por bloques) y **walk-forward** anual.
  G. **Otro bono.** LQD e IEF nacen en 2002, HYG en 2007. Se corre la misma
     senal con HYG -el credito de verdad, el que la teoria senala- para ver si
     elegir LQD fue afortunado.

Correr: .venv/Scripts/python.exe -m afuera.agentes.macro.exp_6_ataques
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[3]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from afuera import lab                                    # noqa: E402
from afuera import mecanicas as M                         # noqa: E402
from afuera.datos import cargar                           # noqa: E402
from afuera.agentes.macro import comun as C               # noqa: E402
from afuera.agentes.macro.datos_macro import curva_efectivo  # noqa: E402
from afuera.agentes.macro.exp_5_permutacion import (     # noqa: E402
    cagr_igual_riesgo, duraciones, senal_falsa)

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent
N_PERM = 2000


def main() -> None:
    px = cargar({t: "" for t in ["SPY", "TLT", "IEF", "LQD", "HYG", "^IRX"]})
    px["CASH"] = curva_efectivo(px["^IRX"])
    p = px[["SPY", "TLT", "IEF", "LQD", "HYG", "CASH"]].dropna()
    idx = p.index
    n = len(idx)
    anos = (idx[-1] - idx[0]).days / 365.25
    R = p.pct_change().fillna(0.0).values
    r_cash = p["CASH"].pct_change().fillna(0.0).values
    col = {c: i for i, c in enumerate(p.columns)}

    W_vara = M.pesos_fijos(p, {"SPY": 0.6, "TLT": 0.4})
    dif = C.verificar_paridad(p, W_vara)
    eq_vara = pd.Series(C.simular_rapido(R, W_vara.values), index=idx)
    mv = lab.metricas(eq_vara)
    vol_obj, cagr_vara = mv["vol"], mv["cagr"]
    tramos = C.cortes(idx, 3)

    print("=== TEST 6: ATAQUES AL SOBREVIVIENTE (spread de credito) ===")
    print(f"{n} ruedas | {idx[0].date()} -> {idx[-1].date()} | {anos:.1f} anios")
    print(f"paridad motor rapido: {dif:.1e}")
    print(f"VARA 60/40 (SPY/TLT): CAGR {cagr_vara:.2%} | Sharpe {mv['sharpe']:.3f} | "
          f"vol {vol_obj:.2%} | MaxDD {mv['max_dd']:.1%}\n")

    def pesos(verde: np.ndarray, cn: dict, cd: dict) -> np.ndarray:
        W = np.zeros((n, R.shape[1]))
        for k, v in cn.items():
            W[verde, col[k]] += v
        for k, v in cd.items():
            W[~verde, col[k]] += v
        return W

    def medir(W: np.ndarray, cost_mult: float = 1.0) -> dict:
        eq = C.simular_rapido(R, W, cost_per_side=lab.COST_PER_SIDE * cost_mult)
        out = {"cagr_ir": cagr_igual_riesgo(eq, r_cash, anos, vol_obj)}
        out["vs_vara_pp"] = (out["cagr_ir"] - cagr_vara) * 100
        s = pd.Series(eq, index=idx)
        m = lab.metricas(s)
        out["sharpe"], out["max_dd"] = m["sharpe"], m["max_dd"]
        for j, (a, b) in enumerate(tramos, 1):
            msk = (idx >= a) & (idx <= b)
            aj = (b - a).days / 365.25
            eqv = C.simular_rapido(R[msk], W_vara.values[msk])
            volv = float((np.diff(eqv) / eqv[:-1]).std() * np.sqrt(lab.TRADING_DAYS))
            cagrv = float(eqv[-1] / eqv[0]) ** (1 / aj) - 1
            eqs = C.simular_rapido(R[msk], W[msk],
                                   cost_per_side=lab.COST_PER_SIDE * cost_mult)
            out[f"t{j}_pp"] = (cagr_igual_riesgo(eqs, r_cash[msk], aj, volv) - cagrv) * 100
        out["min_tramo_pp"] = min(out[f"t{j}_pp"] for j in (1, 2, 3))
        return out

    def senal(bono: str, v: int) -> np.ndarray:
        r = p[bono] / p["IEF"]
        return (r > r.rolling(v).mean()).shift(1).fillna(True).values.astype(bool)

    CN, CD = {"SPY": 1.0}, {"IEF": 1.0}
    cols = ["cagr_ir", "sharpe", "vs_vara_pp", "t1_pp", "t2_pp", "t3_pp",
            "min_tramo_pp"]

    # ------------------------------------------------------ A: pico o meseta -
    print("--- ATAQUE A: PICO O MESETA (ventana de la media movil) ---")
    filas = []
    for v in [20, 30, 40, 60, 80, 100, 110, 120, 126, 130, 140, 160, 180, 200, 252, 300]:
        s = senal("LQD", v)
        filas.append({"ventana": v, "pct_SPY": float(s.mean()),
                      "episodios": len(duraciones(pd.Series(~s, index=idx))),
                      **medir(pesos(s, CN, CD))})
    dfa = pd.DataFrame(filas)
    dfa.to_csv(SALIDA / "t6a_meseta.csv", index=False)
    print(dfa[["ventana", "pct_SPY", "episodios"] + cols].round(3).to_string(index=False))
    print(f"\n  ventanas con ventaja>0 en los 3 tramos: "
          f"{int((dfa.min_tramo_pp > 0).sum())} de {len(dfa)}")
    print(f"  ventaja: mediana {dfa.vs_vara_pp.median():+.2f}pp | "
          f"mejor {dfa.vs_vara_pp.max():+.2f}pp | peor {dfa.vs_vara_pp.min():+.2f}pp")

    # ---------------------------------------------------------- G: HYG vs LQD
    print("\n--- ATAQUE G: LA MISMA SENAL CON HYG (el credito que senala la teoria) ---")
    filas = []
    for v in [63, 100, 126, 160, 252]:
        for bono in ("LQD", "HYG"):
            filas.append({"bono": bono, "ventana": v,
                          **medir(pesos(senal(bono, v), CN, CD))})
    dfg = pd.DataFrame(filas)
    dfg.to_csv(SALIDA / "t6g_hyg.csv", index=False)
    print(dfg[["bono", "ventana"] + cols].round(3).to_string(index=False))

    # ---------------------------------------------- C: la senal o la mezcla? --
    print("\n--- ATAQUE C: CONTRA LA MEZCLA FIJA EQUIVALENTE (sin ninguna senal) ---")
    s126 = senal("LQD", 126)
    pct = float(s126.mean())
    W126 = pesos(s126, CN, CD)
    filas = [{"que": f"interruptor LQD/IEF v126 ({pct:.0%} en SPY)", **medir(W126)}]
    for q in (0.5, 0.6, round(pct, 3), 0.7, 0.8):
        filas.append({"que": f"mezcla FIJA {q:.0%} SPY / {1-q:.0%} IEF",
                      **medir(M.pesos_fijos(p, {"SPY": q, "IEF": 1 - q}).values)})
    filas.append({"que": "mezcla FIJA 60 SPY / 40 TLT (la vara)",
                  **medir(W_vara.values)})
    dfc = pd.DataFrame(filas)
    dfc.to_csv(SALIDA / "t6c_mezcla_fija.csv", index=False)
    print(dfc[["que"] + cols].round(3).to_string(index=False))

    # -------------------------------------------------------- D: costos x3 ---
    print("\n--- ATAQUE D: COSTOS AL TRIPLE ---")
    cambios = int((np.abs(np.diff(W126, axis=0)).sum(axis=1) > 1e-9).sum())
    m1, m3 = medir(W126, 1.0), medir(W126, 3.0)
    print(f"  cambios de cartera: {cambios} en {anos:.1f} anios ({cambios/anos:.1f}/anio)")
    print(f"  costo normal   : CAGR {m1['cagr_ir']:.2%}  ventaja {m1['vs_vara_pp']:+.2f}pp")
    print(f"  costo al triple: CAGR {m3['cagr_ir']:.2%}  ventaja {m3['vs_vara_pp']:+.2f}pp"
          f"   (conserva {m3['cagr_ir']/m1['cagr_ir']:.0%} del CAGR)")

    # ------------------------------------------------------ B: permutacion ---
    print(f"\n--- ATAQUE B: PERMUTACION ({N_PERM} senales falsas) ---")
    rng = np.random.default_rng(20260907)
    for bono, v in (("LQD", 126), ("LQD", 252), ("HYG", 126)):
        s = senal(bono, v)
        largos = duraciones(pd.Series(~s, index=idx))
        real = (cagr_igual_riesgo(C.simular_rapido(R, pesos(s, CN, CD)),
                                  r_cash, anos, vol_obj) - cagr_vara) * 100
        nulos = np.array([
            (cagr_igual_riesgo(
                C.simular_rapido(R, pesos(~senal_falsa(n, largos, rng), CN, CD)),
                r_cash, anos, vol_obj) - cagr_vara) * 100 for _ in range(N_PERM)])
        pv = float((nulos >= real).mean())
        print(f"  {bono}/IEF v{v}: {len(largos)} episodios | real {real:+.2f}pp | "
              f"falsas: mediana {np.median(nulos):+.2f} p95 "
              f"{np.percentile(nulos,95):+.2f} max {nulos.max():+.2f} | p={pv:.3f}"
              f" -> {'SIGNIFICATIVA' if pv < 0.05 else 'NO distinguible del azar'}")

    # ---------------------------------------------- E: ruina y walk-forward --
    print("\n--- ATAQUE E: RUINA (bootstrap por bloques) Y WALK-FORWARD ---")
    eq_sig = pd.Series(C.simular_rapido(R, W126), index=idx)
    esc, _ = C.escalar_a_vol(eq_sig, p["CASH"], vol_obj)
    for nom, c in (("interruptor LQD/IEF v126", esc), ("VARA 60/40", eq_vara)):
        b = lab.bootstrap(c)
        r = c.pct_change().dropna()
        vent = [float((1 + r.iloc[i:i + 252]).prod() - 1)
                for i in range(0, len(r) - 252, 252)]
        print(f"  {nom:26s} P(ruina50%) {b['p_ruina50']:.2%} | P(anio neg) "
              f"{b['p_year_neg']:.1%} | walk-forward {len(vent)} ventanas, "
              f"{np.mean(np.array(vent) > 0):.0%} positivas")


if __name__ == "__main__":
    main()
