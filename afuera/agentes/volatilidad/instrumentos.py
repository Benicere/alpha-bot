"""
Construccion de los vehiculos de volatilidad, y la trampa que hay que declarar.

Tres hechos que salieron de auditar.py y que condicionan TODO lo que sigue:

1. SVXY NO es un instrumento: son dos pegados. Beta contra VIXY = -1.000 hasta
   feb-2018 y -0.501 desde abr-2018. ProShares le cambio el mandato despues del
   desastre. Backtestear "SVXY 2011-2026" es backtestear una quimera: mide un
   producto que nunca existio con ese perfil de riesgo en todo el periodo.

2. El 5-6 de febrero de 2018 los cierres de VIXY MIENTEN sobre lo que le paso a
   un short vol. VIXY (long vol, +1x) hizo +34,2% y -3,2%: dos dias, +29,9%.
   Un -1x diario sobre ESOS cierres habria perdido 32%. SVXY, que era ese -1x,
   perdio 88,4%. La diferencia no es un error de datos: los fondos de vol se
   rebalancean contra el settlement de las 16:15, y ese dia los futuros de VIX
   se dispararon ~96% entre las 16:00 y las 16:15. El fondo tuvo que recomprar
   en el pico, despues del cierre de la pantalla.

   Consecuencia operativa: cualquier short vol sintetico armado con cierres
   SUBESTIMA la cola por un factor de ~3. Se declara y se corrige a mano.

3. La historia negociable empieza en 2011. No hay 2008. Para un short vol eso
   no es un detalle: es no tener el peor evento de volatilidad de la era
   moderna en la muestra. Se ataca aparte con el VRP sintetico desde 1990.
"""
from __future__ import annotations
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
import numpy as np
import pandas as pd
from afuera.datos import cargar

COSTO_VOL = 0.0010      # 0.10% por lado: VXX/SVXY tienen spread ancho
COSTO_ETF = 0.0003      # 0.03%: SPY/TLT


def series(tickers: list[str]) -> pd.DataFrame:
    """Carga cada ticker por separado y los junta SIN recortar al mas corto."""
    return pd.DataFrame({t: cargar({t: ""})[t] for t in tickers})


def sintetico(ret_base: pd.Series, k: float) -> pd.Series:
    """Precio de un fondo apalancado k veces con rebalanceo DIARIO.

    k negativo = short. El rebalanceo diario es lo que hace que estos productos
    se coman a si mismos con volatilidad alta (beta slippage), y es tambien lo
    que los mata en un dia: si el subyacente sube mas de 1/|k|, el fondo vale
    cero. Simular esto como "posicion corta que no se rebalancea" seria regalar
    el resultado.
    """
    r = (k * ret_base).clip(lower=-0.999)     # -100% = fondo liquidado
    return (1.0 + r).cumprod()


def auditar_divergencia(df: pd.DataFrame) -> None:
    """Cuanto miente el sintetico de cierres contra el -1x que existio."""
    sv = df[["SVXY", "VIXY"]].dropna()
    r = sv.pct_change().dropna()
    pre = r.loc[:"2018-02-01"]
    ordinario = pre[pre["VIXY"].abs() < 0.10]
    print("  dias ordinarios pre-2018 (|VIXY| < 10%):")
    print(f"    error medio |SVXY - (-1*VIXY)| = "
          f"{(ordinario['SVXY'] + ordinario['VIXY']).abs().mean()*100:.3f} pp/dia")
    ev = r.loc["2018-02-02":"2018-02-09"]
    real = (1 + ev["SVXY"]).prod() - 1
    sint = (1 + (-1 * ev["VIXY"]).clip(lower=-0.999)).prod() - 1
    print(f"  semana del 2 al 9 de feb 2018:")
    print(f"    SVXY real (el -1x que existia)      {real*100:+7.1f}%")
    print(f"    sintetico -1x sobre cierres de VIXY {sint*100:+7.1f}%")
    print(f"    el sintetico se come {abs(real-sint)*100:.0f} puntos de perdida que SI pasaron")
    print(f"    peor dia real SVXY: {ev['SVXY'].min()*100:+.1f}%  |  "
          f"sintetico: {(-1*ev['VIXY']).min()*100:+.1f}%")


def construir() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Devuelve (precios, senales). Precios: lo que se puede comprar."""
    df = series(["^VIX", "^VIX3M", "^VIX9D", "^VVIX", "VIXY", "SVXY",
                 "VXX", "UVXY", "SPY", "TLT"])

    r_vixy = df["VIXY"].pct_change()
    px = pd.DataFrame(index=df.index)
    px["SPY"] = df["SPY"]
    px["TLT"] = df["TLT"]
    px["LONGVOL"] = df["VIXY"]
    # SHORT1X: el perfil de XIV/SVXY-viejo. Es el que hay que reportar aunque
    # subestime feb-2018, porque es el unico que se puede construir consistente.
    px["SHORT1X"] = sintetico(r_vixy, -1.0)
    # SHORT05X: lo que ES SVXY hoy (-0.5x), aplicado a TODA la historia.
    px["SHORT05X"] = sintetico(r_vixy, -0.5)
    px["SHORT03X"] = sintetico(r_vixy, -0.3)
    px["SVXY_REAL"] = df["SVXY"]      # la quimera, para comparar
    px["EFECTIVO"] = 1.0

    sig = pd.DataFrame(index=df.index)
    sig["VIX"] = df["^VIX"]
    sig["VIX3M"] = df["^VIX3M"]
    sig["VIX9D"] = df["^VIX9D"]
    sig["VVIX"] = df["^VVIX"]
    # Term structure. <1 = contango (la curva paga por rolear) ; >1 = backwardation.
    sig["TS"] = df["^VIX"] / df["^VIX3M"]
    sig["TS9"] = df["^VIX9D"] / df["^VIX"]
    # Vol realizada del SPY, cerrada en t (usa retornos hasta t inclusive).
    rs = df["SPY"].pct_change()
    for w in (10, 21, 63):
        sig[f"RV{w}"] = rs.rolling(w).std() * np.sqrt(252) * 100
    # VRP = implicita - realizada. Positivo = te pagan por vender seguro.
    sig["VRP"] = sig["VIX"] - sig["RV21"]
    sig["VRP_R"] = sig["VIX"] / sig["RV21"]
    return px, sig


if __name__ == "__main__":
    df = series(["SVXY", "VIXY"])
    print("=== cuanto miente el sintetico ===")
    auditar_divergencia(df)
    px, sig = construir()
    print("\n=== instrumentos construidos ===")
    for c in px.columns:
        s = px[c].dropna()
        if c == "EFECTIVO":
            continue
        print(f"  {c:10s} {len(s):5d} dias  {s.index[0].date()} -> {s.index[-1].date()}")
    print("\n=== senales ===")
    print(sig.dropna(subset=["TS"]).describe().round(2).to_string())
