"""
Fragilidad del unico resultado grande: short vol filtrado por term structure.

Dos preguntas que no perdonan:

  H - SENSIBILIDAD AL UMBRAL. El backtest eligio TS<1.00. Ese numero tiene
      justificacion teorica (1.00 es la frontera contango/backwardation, no un
      parametro barrido), asi que no es overfit de grid. Pero si mover el umbral
      un pelo cambia el resultado, el resultado no es del mercado: es del pelo.

  I - DEMORA DE EJECUCION. El backtest ejecuta con la senal del cierre anterior.
      En la vida real la orden entra al dia siguiente y a veces al otro. En el
      trend de cripto un dia de demora se comio un cuarto del resultado; aca hay
      que medir lo mismo, porque toda la supervivencia del short vol depende de
      salir a tiempo el dia exacto en que la curva se da vuelta.
"""
from __future__ import annotations
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
import numpy as np
import pandas as pd
from afuera import lab
from instrumentos import construir, COSTO_VOL, COSTO_ETF
from correr import pesos, INI, FIN

SAL = pathlib.Path(__file__).parent
pd.set_option("display.width", 200)

px, sig = construir()
px, sig = px.loc[INI:FIN], sig.loc[INI:FIN]
ok = px[["SPY", "TLT", "LONGVOL", "SHORT1X"]].notna().all(axis=1) & sig["TS"].notna()
px, sig = px[ok], sig[ok]
idx = px.index


def corre(en: pd.Series, activo="SHORT1X", demora=0):
    w = en.shift(demora).fillna(0.0)
    c = lab.simular(px[[activo]], pesos(idx, **{activo: w}),
                    cost_per_side=COSTO_VOL)[0]
    m = lab.metricas(c)
    return {"cagr": m["cagr"], "sharpe": m["sharpe"], "max_dd": m["max_dd"],
            "peor_dia": float(c.pct_change().min())}


print("=" * 92)
print("H - SENSIBILIDAD AL UMBRAL DE TERM STRUCTURE (activo: short vol 1x)")
print("=" * 92)
filas = []
for thr in (0.90, 0.94, 0.96, 0.98, 0.99, 1.00, 1.01, 1.02, 1.05, 1.10, 99):
    en = (sig["TS"] < thr).astype(float)
    et = "sin filtro" if thr == 99 else "TS < {:.2f}".format(thr)
    filas.append({"umbral": et, "dias_dentro_%": en.mean() * 100, **corre(en)})
h = pd.DataFrame(filas)
h.to_csv(SAL / "fragilidad_h_umbral.csv", index=False)
hv = h.copy()
for c in ("cagr", "max_dd", "peor_dia", "dias_dentro_%"):
    hv[c] = (hv[c] * (1 if c == "dias_dentro_%" else 100)).round(1)
hv["sharpe"] = hv["sharpe"].round(2)
print(hv.to_string(index=False))

print("\n" + "=" * 92)
print("I - DEMORA DE EJECUCION (umbral fijo en 1.00)")
print("=" * 92)
en = (sig["TS"] < 1.00).astype(float)
filas = []
for d in (0, 1, 2, 3):
    r = corre(en, demora=d)
    filas.append({"demora_dias": d, **r})
i = pd.DataFrame(filas)
i.to_csv(SAL / "fragilidad_i_demora.csv", index=False)
iv = i.copy()
for c in ("cagr", "max_dd", "peor_dia"):
    iv[c] = (iv[c] * 100).round(1)
iv["sharpe"] = iv["sharpe"].round(2)
print(iv.to_string(index=False))
base = i.iloc[0]["cagr"]
print("\n   un solo dia de demora se lleva {:.0f}% del CAGR ({:.1f}% -> {:.1f}%)".format(
    (1 - i.iloc[1]["cagr"] / base) * 100, base * 100, i.iloc[1]["cagr"] * 100))

print("\n" + "=" * 92)
print("I bis - LO MISMO EN LOS TRES DESASTRES: cuanto come el filtro demorado")
print("=" * 92)
r_short = px["SHORT1X"].pct_change()
for etiqueta, ini, fin in [("FEB 2018", "2018-02-02", "2018-02-09"),
                           ("MAR 2020", "2020-02-24", "2020-03-20"),
                           ("AGO 2024", "2024-08-02", "2024-08-08")]:
    linea = "   {:9s}".format(etiqueta)
    for d in (0, 1, 2):
        w = en.shift(d).fillna(0.0)
        tramo = (1 + (w.shift(1).fillna(0.0) * r_short).loc[ini:fin]).prod() - 1
        linea += "  demora {}d: {:+7.1f}%".format(d, tramo * 100)
    print(linea)
print("\n   (con el sintetico, que ya subestima feb-2018 en 38 puntos)")

print("\n" + "=" * 92)
print("J - COSTOS AL TRIPLE sobre el mejor short vol")
print("=" * 92)
for mult, et in ((1.0, "0.10% por lado"), (3.0, "0.30% por lado")):
    c = lab.simular(px[["SHORT1X"]], pesos(idx, SHORT1X=en),
                    cost_per_side=COSTO_VOL, cost_mult=mult)[0]
    m = lab.metricas(c)
    print("   {:16s} CAGR {:5.1f}%  Sharpe {:.2f}".format(et, m["cagr"] * 100, m["sharpe"]))
