"""Auditoria de las series de volatilidad ANTES de backtestear nada.

Pregunta que hay que contestar primero: las series contienen febrero 2018 y
marzo 2020? Si un backtest de short vol no tiene el 5 de febrero de 2018
adentro, no esta midiendo short vol: esta midiendo un mundo que no existio.
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
import pandas as pd
from afuera.datos import cargar

pd.set_option("display.width", 200)

px = cargar({t: "" for t in ["^VIX", "^VIX3M", "VIXY", "SVXY", "VXX", "UVXY", "SPY"]})
# cargar() hace dropna(how=any) -> se recorta al mas corto. Cargamos de a uno.
series = {}
for t in ["^VIX", "^VIX3M", "^VIX9D", "VIXY", "SVXY", "VXX", "UVXY", "SPY", "TLT"]:
    series[t] = cargar({t: ""})[t]
df = pd.DataFrame(series)

for etiqueta, ini, fin in [("FEB 2018 (XIV)", "2018-02-01", "2018-02-09"),
                           ("MAR 2020 (covid)", "2020-03-09", "2020-03-19"),
                           ("AGO 2024 (yen)", "2024-08-01", "2024-08-07")]:
    print(f"\n=== {etiqueta} ===")
    sub = df.loc[ini:fin]
    print(sub.round(2).to_string())
    print("\n  retornos diarios %:")
    print((sub.pct_change() * 100).round(1).to_string())

print("\n=== huecos al final (^VIX3M se corta antes) ===")
print(df[["^VIX", "^VIX3M", "^VIX9D"]].tail(3).to_string())
print("\n=== SVXY: cambio de mandato -1x -> -0.5x (marzo 2018) ===")
sv = df[["SVXY", "VIXY"]].dropna()
r = sv.pct_change().dropna()
for etiq, ini, fin in [("2011-2018-02 (-1x)", "2011-10-04", "2018-02-01"),
                       ("2018-04 en adelante (-0.5x)", "2018-04-01", "2026-09-04")]:
    tr = r.loc[ini:fin]
    beta = (tr["SVXY"].cov(tr["VIXY"]) / tr["VIXY"].var())
    print(f"  {etiq:32s} beta SVXY vs VIXY = {beta:+.3f}  (n={len(tr)})")
