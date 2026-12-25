"""
MACRO - construccion de las series que el proyecto no tenia.

Dos problemas que hay que resolver ANTES de correr un solo backtest, y que si se
resuelven mal invalidan todo lo que venga despues:

1. **El efectivo no es gratis y no siempre rindio cero.** Toda estrategia de
   regimen tiene un estado "afuera del riesgo". `lab.simular` trata el peso no
   asignado como 0% de retorno. Eso es aceptable en cripto (2019-2026, tasas
   cerca de cero) y es una MENTIRA en 1981, cuando una letra del Tesoro a 3
   meses pagaba 14% anual. Modelar el efectivo como 0% durante los 80 hace que
   "irse a efectivo" parezca una decision terrible cuando en realidad era el
   mejor activo del anio. Solucion: CASH es un activo mas, con su curva de
   capitalizacion construida desde ^IRX.

2. **Antes de 2002 no existen los ETF de bonos.** TLT/IEF/SHY nacen el
   30/07/2002. Sin ellos el periodo largo (56 anios) no tiene con que comparar
   acciones. Solucion: bono sintetico de vencimiento constante, revalorizado
   dia a dia desde el rendimiento de Yahoo. NO es un invento: es el metodo
   estandar para reconstruir retornos de bonos, y aca se VALIDA contra IEF y
   TLT en los 24 anios donde ambos existen. Si la validacion no diera, el
   periodo largo se cae y hay que decirlo.

Declaraciones obligatorias (el pre-registro del proyecto exige que los
asteriscos esten arriba, no en una nota al pie):

  - ^GSPC NO incluye dividendos. Subestima el retorno de las acciones en ~2%
    anual (el dividend yield promedio del S&P desde 1970). Donde se usa, se usa
    para TODAS las ramas de la comparacion por igual, asi que el sesgo es comun
    y no favorece a la estrategia - pero los CAGR absolutos del periodo largo
    hay que leerlos sabiendo esto.
  - ^IRX es el rendimiento de descuento de la letra a 3 meses. Se convierte a
    devengo diario simple. No hay costo de transaccion sobre el efectivo.
  - El bono sintetico no tiene costo de rolleo ni spread bid-ask. Un fondo real
    a 10 anios pierde ~0,10-0,15% anual contra este sintetico. Esta declarado.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[3]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from afuera.datos import cargar          # noqa: E402

TASAS = {"^IRX": "3m", "^FVX": "5a", "^TNX": "10a", "^TYX": "30a"}


# --------------------------------------------------------------- efectivo ---
def curva_efectivo(irx: pd.Series) -> pd.Series:
    """
    Curva de capitalizacion de una letra del Tesoro a 3 meses, renovada.

    ^IRX viene en % anual. El devengo diario es y/100/252. Se usa el rendimiento
    de AYER para devengar HOY (no se puede cobrar una tasa antes de conocerla).
    """
    diario = (irx.shift(1) / 100.0 / 252.0).fillna(0.0)
    return (1.0 + diario).cumprod()


# ---------------------------------------------------------- bono sintetico ---
def _precio_par(y_pct: np.ndarray, cupon_pct: np.ndarray, anios: float) -> np.ndarray:
    """Precio (base 100) de un bono con cupon semestral, revaluado al rendimiento y."""
    r = y_pct / 200.0                      # tasa por periodo (semestral)
    n = 2.0 * anios
    c = cupon_pct / 2.0                    # cupon por periodo, base 100
    r = np.where(np.abs(r) < 1e-9, 1e-9, r)
    desc = (1.0 + r) ** (-n)
    return c * (1.0 - desc) / r + 100.0 * desc


def bono_sintetico(y: pd.Series, anios: float) -> pd.Series:
    """
    Retorno total de un bono de vencimiento CONSTANTE `anios`, dia a dia.

    Cada dia se tiene un bono a la par emitido ayer (cupon = rendimiento de
    ayer) y hoy se lo revalua al rendimiento de hoy, con un dia menos de vida.
    El retorno del dia es la suma del cupon devengado mas el cambio de precio.
    Al dia siguiente se vuelve a "emitir a la par": eso es exactamente lo que
    hace un indice de vencimiento constante.
    """
    y = y.dropna()
    yp = y.shift(1)
    ok = yp.notna()
    y_hoy, y_ayer = y[ok].values, yp[ok].values

    precio = _precio_par(y_hoy, y_ayer, anios - 1.0 / 252.0)
    cambio = (precio - 100.0) / 100.0
    cupon = y_ayer / 100.0 / 252.0
    r = cambio + cupon

    s = pd.Series(0.0, index=y.index)
    s[ok] = r
    return (1.0 + s).cumprod()


# ------------------------------------------------------------- validacion ---
def validar_sintetico(verbose: bool = True) -> pd.DataFrame:
    """Compara el bono sintetico contra los ETF reales donde ambos existen."""
    px = cargar({"^FVX": "", "^TNX": "", "^TYX": "", "IEF": "", "TLT": "", "SHY": ""})
    filas = []
    pares = [("^TNX", 8.0, "IEF", "sint 8a vs IEF (7-10a)"),
             ("^TYX", 24.0, "TLT", "sint 24a vs TLT (20a+)"),
             ("^FVX", 5.0, "IEF", "sint 5a vs IEF (control)")]
    for tk, anios, etf, nombre in pares:
        sint = bono_sintetico(px[tk], anios)
        a = sint.pct_change().dropna()
        b = px[etf].pct_change().dropna()
        idx = a.index.intersection(b.index)
        a, b = a[idx], b[idx]
        anos = (idx[-1] - idx[0]).days / 365.25
        filas.append({
            "comparacion": nombre,
            "n": len(idx),
            "corr_diaria": float(a.corr(b)),
            "vol_sint": float(a.std() * np.sqrt(252)),
            "vol_etf": float(b.std() * np.sqrt(252)),
            "cagr_sint": float((1 + a).prod() ** (1 / anos) - 1),
            "cagr_etf": float((1 + b).prod() ** (1 / anos) - 1),
        })
    df = pd.DataFrame(filas)
    if verbose:
        print("\n=== VALIDACION DEL BONO SINTETICO (2002-2026) ===")
        print(df.round(4).to_string(index=False))
    return df


# ----------------------------------------------------------------- paneles ---
def panel_largo() -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    1970-2026. Devuelve (precios, macro).

    precios: ACCIONES (^GSPC, sin dividendos), BONO10 (sintetico), CASH.
    macro:   niveles de tasas y la pendiente de la curva.
    """
    px = cargar({"^GSPC": "", "^IRX": "", "^TNX": "", "^FVX": ""})
    precios = pd.DataFrame({
        "ACCIONES": px["^GSPC"],
        "BONO10": bono_sintetico(px["^TNX"], 10.0),
        "CASH": curva_efectivo(px["^IRX"]),
    }).dropna()
    macro = pd.DataFrame({
        "y3m": px["^IRX"], "y5a": px["^FVX"], "y10a": px["^TNX"],
        "pendiente": px["^TNX"] - px["^IRX"],
        "pendiente_5_3": px["^FVX"] - px["^IRX"],
    }).reindex(precios.index)
    return precios, macro


def panel_moderno(tickers: list[str] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """2002-2026 con ETF reales (dividendos incluidos) + CASH + macro."""
    tickers = tickers or ["SPY", "TLT", "IEF", "SHY", "GLD", "LQD", "TIP", "DBC", "EFA"]
    px = cargar({t: "" for t in tickers + ["^IRX", "^TNX", "^FVX", "^TYX"]})
    precios = px[tickers].copy()
    precios["CASH"] = curva_efectivo(px["^IRX"])
    precios = precios.dropna()
    macro = pd.DataFrame({
        "y3m": px["^IRX"], "y5a": px["^FVX"], "y10a": px["^TNX"], "y30a": px["^TYX"],
        "pendiente": px["^TNX"] - px["^IRX"],
    }).reindex(precios.index)
    return precios, macro


if __name__ == "__main__":
    validar_sintetico()

    p, m = panel_largo()
    anos = (p.index[-1] - p.index[0]).days / 365.25
    print(f"\n=== PANEL LARGO === {len(p)} ruedas | "
          f"{p.index[0].date()} -> {p.index[-1].date()} | {anos:.1f} anios")
    for c in p.columns:
        r = p[c].pct_change().dropna()
        print(f"  {c:9s} CAGR {(p[c].iloc[-1]/p[c].iloc[0])**(1/anos)-1:7.2%}  "
              f"vol {r.std()*np.sqrt(252):6.2%}")
    print("\n  pendiente de la curva (^TNX - ^IRX):")
    print(f"    media {m['pendiente'].mean():.2f}  mediana {m['pendiente'].median():.2f}  "
          f"min {m['pendiente'].min():.2f}  max {m['pendiente'].max():.2f}")
    print(f"    dias invertida (<0): {(m['pendiente']<0).sum()} de {len(m)} "
          f"({(m['pendiente']<0).mean():.1%})")
