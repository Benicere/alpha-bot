"""
Grid de estrategias de prima de riesgo de volatilidad (VRP).

Cableado: la senal se cierra en la barra t con datos hasta t inclusive, y el
motor aplica los pesos de t al retorno de t+1. Un dia de demora, siempre.

Ventana comun: 2011-01-05 -> 2026-07-17. Empieza cuando existe VIXY (el unico
vehiculo de vol con historia continua y mandato estable) y termina cuando Yahoo
deja de publicar ^VIX3M. Se corta ahi en vez de arrastrar la ultima senal 7
semanas: rellenar una senal muerta es inventar decisiones que nadie tomo.
"""
from __future__ import annotations
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
import numpy as np
import pandas as pd
from afuera import lab
from instrumentos import construir, COSTO_VOL, COSTO_ETF

INI, FIN = "2011-01-05", "2026-07-17"


def pesos(idx, **cols) -> pd.DataFrame:
    w = pd.DataFrame(0.0, index=idx, columns=list(cols))
    for c, v in cols.items():
        w[c] = v
    return w.fillna(0.0)


def evaluar(nombre, close, tw, costo, **kw) -> dict:
    curva, st = lab.simular(close, tw, cost_per_side=costo, **kw)
    m = lab.metricas(curva)
    d = curva.pct_change().dropna()
    m.update(nombre=nombre, peor_dia=float(d.min()), mejor_dia=float(d.max()),
             expo=st["expo_media"], turnover=st["turnover"], curva=curva)
    return m


def main():
    px, sig = construir()
    px, sig = px.loc[INI:FIN], sig.loc[INI:FIN]
    # ventana donde TODO lo necesario existe
    ok = px[["SPY", "TLT", "LONGVOL", "SHORT1X"]].notna().all(axis=1) & sig["TS"].notna()
    px, sig = px[ok], sig[ok]
    idx = px.index
    print(f"Ventana: {idx[0].date()} -> {idx[-1].date()}  |  {len(idx)} ruedas  "
          f"|  {(idx[-1]-idx[0]).days/365.25:.1f} anios\n")

    filas = []
    curvas = {}

    def add(m):
        curvas[m["nombre"]] = m.pop("curva")
        filas.append(m)

    # ---------------- VARAS ------------------------------------------------
    add(evaluar("VARA hold SPY", px[["SPY"]], pesos(idx, SPY=1.0), COSTO_ETF))
    add(evaluar("VARA 60/40", px[["SPY", "TLT"]],
                pesos(idx, SPY=0.6, TLT=0.4), COSTO_ETF))
    add(evaluar("VARA hold SVXY real (quimera)", px[["SVXY_REAL"]].ffill(),
                pesos(idx, SVXY_REAL=1.0), COSTO_VOL))

    # ---------------- 1. SHORT VOL PURO (sin senal) ------------------------
    for k in ("SHORT1X", "SHORT05X", "SHORT03X"):
        add(evaluar(f"1. hold {k}", px[[k]], pesos(idx, **{k: 1.0}), COSTO_VOL))

    # ---------------- 2. TERM STRUCTURE: short vol solo en contango --------
    for k in ("SHORT1X", "SHORT05X"):
        for thr in (0.85, 0.90, 0.95, 1.00):
            for suav in (1, 3, 5):
                ts = sig["TS"].rolling(suav).mean()
                en = (ts < thr).astype(float)
                add(evaluar(f"2. TS<{thr} suav{suav} {k}", px[[k]],
                            pesos(idx, **{k: en}), COSTO_VOL))

    # ---------------- 3. VRP directo: vender vol si la prima es gorda ------
    for k in ("SHORT1X", "SHORT05X"):
        for thr in (0.0, 2.0, 4.0, 6.0):
            en = (sig["VRP"] > thr).astype(float)
            add(evaluar(f"3. VRP>{thr} {k}", px[[k]], pesos(idx, **{k: en}), COSTO_VOL))
        for thr in (1.1, 1.3, 1.5):
            en = (sig["VRP_R"] > thr).astype(float)
            add(evaluar(f"3. VRPratio>{thr} {k}", px[[k]],
                        pesos(idx, **{k: en}), COSTO_VOL))

    # ---------------- 4. TS + VRP combinados -------------------------------
    for k in ("SHORT1X", "SHORT05X"):
        for tthr in (0.90, 0.95):
            for vthr in (0.0, 3.0):
                en = ((sig["TS"] < tthr) & (sig["VRP"] > vthr)).astype(float)
                add(evaluar(f"4. TS<{tthr}+VRP>{vthr} {k}", px[[k]],
                            pesos(idx, **{k: en}), COSTO_VOL))
    # curva corta (VIX9D/VIX) como alerta temprana
    for k in ("SHORT1X", "SHORT05X"):
        for thr in (0.95, 1.00):
            en = ((sig["TS"] < 0.95) & (sig["TS9"] < thr)).astype(float)
            add(evaluar(f"4. TS<0.95+TS9<{thr} {k}", px[[k]],
                        pesos(idx, **{k: en}), COSTO_VOL))

    # ---------------- 5. SHORT VOL CON VOL TARGETING -----------------------
    for k in ("SHORT1X", "SHORT05X"):
        for vt in (0.10, 0.15, 0.20):
            en = (sig["TS"] < 0.95).astype(float)
            add(evaluar(f"5. TS<0.95 volT{vt:.0%} {k}", px[[k]],
                        pesos(idx, **{k: en}), COSTO_VOL,
                        vol_target=vt, max_leverage=1.0))

    # ---------------- 6. VIX COMO FILTRO SOBRE DIRECCIONAL -----------------
    for thr in (0.95, 1.00):
        en = (sig["TS"] < thr).astype(float)
        add(evaluar(f"6. SPY si TS<{thr} sino cash", px[["SPY"]],
                    pesos(idx, SPY=en), COSTO_ETF))
        add(evaluar(f"6. SPY si TS<{thr} sino TLT", px[["SPY", "TLT"]],
                    pesos(idx, SPY=en, TLT=1 - en), COSTO_ETF))
    for thr in (20, 25, 30):
        en = (sig["VIX"] < thr).astype(float)
        add(evaluar(f"6. SPY si VIX<{thr} sino cash", px[["SPY"]],
                    pesos(idx, SPY=en), COSTO_ETF))

    # ---------------- 7. MEZCLAS: short vol + SPY / TLT --------------------
    # Umbral 1.00 (la frontera contango/backwardation), el mismo que usan los
    # ataques. Antes iba 0.95 y quedaban dos familias con umbrales distintos:
    # comparar entre bloques del grid habria sido comparar otra cosa.
    for k in ("SHORT1X", "SHORT05X"):
        en = (sig["TS"] < 1.00).astype(float)
        for wv in (0.10, 0.20, 0.30, 0.50):
            add(evaluar(f"7. {wv:.0%} {k}(TS) + {1-wv:.0%} SPY", px[["SPY", k]],
                        pesos(idx, SPY=1 - wv, **{k: en * wv}), COSTO_VOL))
            add(evaluar(f"7. {wv:.0%} {k}(TS) + {1-wv:.0%} 60/40",
                        px[["SPY", "TLT", k]],
                        pesos(idx, SPY=(1 - wv) * 0.6, TLT=(1 - wv) * 0.4,
                              **{k: en * wv}), COSTO_VOL))

    # ---------------- 8. LONG VOL como seguro (el lado opuesto) ------------
    for thr in (1.00, 1.05):
        en = (sig["TS"] > thr).astype(float)
        add(evaluar(f"8. SPY + 5% LONGVOL si TS>{thr}", px[["SPY", "LONGVOL"]],
                    pesos(idx, SPY=0.95, LONGVOL=en * 0.05), COSTO_VOL))

    df = pd.DataFrame(filas).set_index("nombre")
    df = df[["cagr", "vol", "sharpe", "max_dd", "calmar", "peor_dia", "mejor_dia",
             "expo", "meses_pos", "peor_mes", "final"]]
    df.to_csv(pathlib.Path(__file__).parent / "resultados.csv")

    pd.set_option("display.width", 250)
    v = df.copy()
    for c in ("cagr", "vol", "max_dd", "peor_dia", "mejor_dia", "meses_pos", "peor_mes"):
        v[c] = (v[c] * 100).round(1)
    for c in ("sharpe", "calmar", "expo", "final"):
        v[c] = v[c].round(2)
    print("=== TODO, ordenado por Sharpe ===")
    print(v.sort_values("sharpe", ascending=False).to_string())
    print(f"\n{len(df)} configuraciones")


if __name__ == "__main__":
    main()
