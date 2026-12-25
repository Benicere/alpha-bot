"""
Las tres preguntas que deciden el veredicto.

1) El filtro de term structure ESQUIVO feb-2018, mar-2020 y ago-2024? Con cuanto
   margen? Si zafo por un dia, no es una propiedad: es una anecdota con suerte.
2) Cuanto vale el filtro si NO zafa? Se le mete a mano el dia real de SVXY.
3) La version implementable (vol targeting en tiempo real, sin conocer la vol
   futura) contra la version escalada ex-post del ataque A. La diferencia entre
   las dos es exactamente cuanta trampa tiene la comparacion a igual riesgo.
"""
from __future__ import annotations
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
import numpy as np
import pandas as pd
from afuera import lab
from afuera.datos import cargar
from instrumentos import construir, COSTO_VOL, COSTO_ETF
from correr import pesos, INI, FIN

SAL = pathlib.Path(__file__).parent
pd.set_option("display.width", 220)

px, sig = construir()
px, sig = px.loc[INI:FIN], sig.loc[INI:FIN]
ok = px[["SPY", "TLT", "LONGVOL", "SHORT1X"]].notna().all(axis=1) & sig["TS"].notna()
px, sig = px[ok], sig[ok]
idx = px.index
ts_en = (sig["TS"] < 1.00).astype(float)

print("=" * 100)
print("1) EL FILTRO Y LOS TRES DESASTRES: estaba adentro o afuera?")
print("=" * 100)
print("   'expuesto' = peso aplicado al retorno de ESE dia (senal del dia anterior)\n")
svxy = cargar({"SVXY": ""})["SVXY"]
r_short = px["SHORT1X"].pct_change()
tabla = pd.DataFrame({
    "TS": sig["TS"].round(3),
    "expuesto_hoy": ts_en.shift(1),
    "ret_short1x_sintetico_%": (r_short * 100).round(1),
    "ret_SVXY_real_%": (svxy.reindex(idx).pct_change() * 100).round(1),
})
for etiqueta, ini, fin in [("FEB 2018", "2018-01-30", "2018-02-09"),
                           ("MAR 2020", "2020-02-20", "2020-03-20"),
                           ("AGO 2024", "2024-07-29", "2024-08-08")]:
    print("   --- {} ---".format(etiqueta))
    sub = tabla.loc[ini:fin]
    if etiqueta == "MAR 2020":
        sub = sub[(sub["ret_short1x_sintetico_%"].abs() > 5) |
                  (sub["expuesto_hoy"].diff() != 0)]
    print(sub.to_string())
    print()

print("   Dias que el filtro estuvo AFUERA, por anio (de {} ruedas):".format(len(idx)))
fuera = (1 - ts_en).groupby(ts_en.index.year).sum().astype(int)
print("   " + fuera.to_string().replace("\n", "\n   "))

print("\n" + "=" * 100)
print("2) Y SI NO ZAFA? El filtro con el golpe real metido a mano")
print("=" * 100)
base = lab.simular(px[["SHORT1X"]], pesos(idx, SHORT1X=ts_en),
                   cost_per_side=COSTO_VOL)[0]
m0 = lab.metricas(base)
print("   filtro TS<1, tal como sale del backtest:")
print("     CAGR {:.1f}%  Sharpe {:.2f}  MaxDD {:.1f}%  peor dia {:.1f}%".format(
    m0["cagr"] * 100, m0["sharpe"], m0["max_dd"] * 100,
    base.pct_change().min() * 100))

# Escenario: el filtro reacciona un dia tarde una sola vez en 15 anios y come
# el dia real de SVXY (-83%). Es UN evento, no una catastrofe inventada.
for shock in (-0.83, -0.50, -0.30):
    r = base.pct_change().fillna(0.0).copy()
    fecha = pd.Timestamp("2018-02-06")
    if fecha in r.index:
        r.loc[fecha] = shock
    c = (1 + r).cumprod()
    m = lab.metricas(c)
    print("   si UN solo dia el filtro llega tarde y come {:.0f}%:".format(shock * 100))
    print("     CAGR {:5.1f}%  Sharpe {:5.2f}  MaxDD {:6.1f}%  "
          "y tarda {} anios en recuperar".format(
              m["cagr"] * 100, m["sharpe"], m["max_dd"] * 100,
              "?" if c.iloc[-1] < c.loc[:fecha].max() else "<15"))

print("\n" + "=" * 100)
print("3) EX-POST vs IMPLEMENTABLE: cuanta trampa tiene el escalado a igual riesgo")
print("=" * 100)
vara = lab.simular(px[["SPY", "TLT"]], pesos(idx, SPY=0.6, TLT=0.4),
                   cost_per_side=COSTO_ETF)[0]
vobj = lab.metricas(vara)["vol"]
print("   VARA 60/40                                CAGR {:.2f}%  Sharpe {:.2f}".format(
    lab.metricas(vara)["cagr"] * 100, lab.metricas(vara)["sharpe"]))
f = vobj / m0["vol"]
r = base.pct_change().fillna(0.0) * f
mex = lab.metricas((1 + r).cumprod())
print("   short vol TS<1 escalado EX-POST a {:.2f}% de vol".format(vobj * 100))
print("     (factor {:.3f}, que nadie conocia en 2011)  CAGR {:.2f}%  Sharpe {:.2f}".format(
    f, mex["cagr"] * 100, mex["sharpe"]))
for vt in (0.10, 0.15):
    c = lab.simular(px[["SHORT1X"]], pesos(idx, SHORT1X=ts_en),
                    cost_per_side=COSTO_VOL, vol_target=vt, max_leverage=1.0)[0]
    m = lab.metricas(c)
    print("   short vol TS<1 con vol targeting REAL a {:.0f}%   CAGR {:.2f}%  "
          "Sharpe {:.2f}  MaxDD {:.1f}%".format(
              vt * 100, m["cagr"] * 100, m["sharpe"], m["max_dd"] * 100))

print("\n" + "=" * 100)
print("4) EL UNICO QUE LE GANO AL 60/40: es real o es ruido?")
print("=" * 100)
mez = lab.simular(px[["SPY", "TLT", "SHORT05X"]],
                  pesos(idx, SPY=.54, TLT=.36, SHORT05X=ts_en * .10),
                  cost_per_side=COSTO_VOL)[0]
dv, dm = vara.pct_change().dropna(), mez.pct_change().dropna()
dif = (dm - dv).dropna()
t = dif.mean() / dif.std() * np.sqrt(len(dif))
print("   10% short vol (0.5x, filtrado) + 90% del 60/40")
print("   diferencia diaria media: {:+.5f}%  |  t-stat = {:.2f}".format(
    dif.mean() * 100, t))
print("   ventaja anual: {:+.2f} puntos de CAGR".format(
    (lab.metricas(mez)["cagr"] - lab.metricas(vara)["cagr"]) * 100))
print("   sobre USD 10.000 son USD {:.0f} por anio. El VPS cuesta USD 72.".format(
    (lab.metricas(mez)["cagr"] - lab.metricas(vara)["cagr"]) * 10000))
print("   costos x3 (0.30% por lado en el vehiculo de vol):")
mez3 = lab.simular(px[["SPY", "TLT", "SHORT05X"]],
                   pesos(idx, SPY=.54, TLT=.36, SHORT05X=ts_en * .10),
                   cost_per_side=COSTO_VOL, cost_mult=3.0)[0]
print("     CAGR {:.2f}% (vs {:.2f}% del 60/40) -> la ventaja {}".format(
    lab.metricas(mez3)["cagr"] * 100, lab.metricas(vara)["cagr"] * 100,
    "sobrevive" if lab.metricas(mez3)["cagr"] > lab.metricas(vara)["cagr"] else "DESAPARECE"))

pd.DataFrame({"vara_6040": vara, "shortvol_TS": base, "mezcla_10pct": mez}).to_csv(
    SAL / "curvas_principales.csv")
