"""
Descarga y arma el PANEL de acciones individuales.

Diferencia clave contra `afuera/datos.py`: aquel hace `dropna(how="any")`, o sea
se queda solo con los dias en que TODOS los activos cotizaron. Para seis ETFs
que arrancan casi juntos eso esta bien. Para 60-90 acciones que empiezan a
cotizar en decadas distintas (JNJ en 1970, GS en 1999) seria una masacre: el
panel entero arrancaria en 1999 y se perderian 29 anios de historia.

Aca el panel se arma con NaN para lo que todavia no cotiza, y el universo es
DINAMICO: en cada fecha solo compiten las acciones que ya tienen precio y
suficiente historia para calcular la senial. Es lo que hace un indice de verdad
y es lo unico honesto cuando las fechas de alta son distintas.

Los precios son AJUSTADOS (dividendos + splits) — para acciones como KO o XOM,
que pagaron 3-4% anual en dividendos durante 50 anios, ignorar eso seria
borrar mas de la mitad del rendimiento total.
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

DIR = Path(__file__).resolve().parent.parent.parent / "data"
DIR.mkdir(exist_ok=True)

HEADERS = {"User-Agent": "Mozilla/5.0"}
URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{t}"
       "?period1=0&period2=9999999999&interval=1d&events=div%2Csplit")

# Los 28 del Dow que dio el enunciado (todos vivos en 2026 -> sesgo declarado).
DOW = ["AAPL", "MSFT", "JNJ", "JPM", "XOM", "PG", "KO", "WMT", "CAT", "BA",
       "MMM", "IBM", "GE", "CVX", "MRK", "PFE", "DIS", "HD", "MCD", "NKE",
       "INTC", "CSCO", "VZ", "T", "GS", "AXP", "TRV", "UNH"]

# Ampliacion: S&P 100 / large caps con historia larga. Se prueban todos y se
# conservan los que Yahoo devuelva con suficiente historia.
AMPLIACION = [
    "ABT", "ADM", "ADP", "AEP", "AIG", "AMGN", "APD", "BAC", "BAX", "BDX",
    "BMY", "BK", "C", "CL", "CMCSA", "COP", "COST", "CPB", "D", "DE",
    "DHR", "DOV", "DUK", "ECL", "EMR", "ETN", "F", "FDX", "GD", "GIS",
    "GPC", "HAL", "HON", "HPQ", "HSY", "ITW", "K", "KMB", "KR", "LLY",
    "LMT", "LOW", "MDT", "MO", "MU", "NEM", "NOC", "NSC", "PEP", "PGR",
    "PH", "PNC", "PPG", "RTX", "SHW", "SLB", "SO", "SYY", "TGT", "TXN",
    "UNP", "USB", "VFC", "WFC", "WY", "XEL", "ADBE", "AMAT", "ORCL",
    "SWK", "IP", "LUV", "MAS", "NUE", "OXY", "PCAR", "R", "ROK", "SNA",
    "TAP", "WHR", "AFL", "APH", "CAG", "CINF", "CLX", "GLW", "HRL", "JCI",
    "LEN", "MAT", "MCO", "NEE", "PKG", "PSA", "SPGI", "STT", "SYK", "TFC",
    "TMO", "TSN", "VMC", "WBA", "WM", "ZBH",
]

REFERENCIAS = {"SPY": "S&P 500 ETF", "^GSPC": "S&P 500 indice",
               "^DJI": "Dow Jones indice"}


def _bajar(ticker: str) -> pd.DataFrame:
    r = requests.get(URL.format(t=ticker), timeout=30, headers=HEADERS)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    ts = res["timestamp"]
    quote = res["indicators"]["quote"][0]
    df = pd.DataFrame({
        "date": pd.to_datetime(ts, unit="s", utc=True).normalize(),
        "close": quote["close"],
    })
    adj = res["indicators"].get("adjclose")
    if adj and adj[0].get("adjclose"):
        df["adjclose"] = adj[0]["adjclose"]
    else:
        print(f"  AVISO {ticker}: sin adjclose")
        df["adjclose"] = df["close"]
    return df.dropna(subset=["adjclose"]).set_index("date")


def serie(ticker: str, refrescar: bool = False) -> pd.Series | None:
    f = DIR / f"{ticker.replace('^', '_')}.csv"
    if f.exists() and not refrescar:
        df = pd.read_csv(f, index_col=0, parse_dates=True)
    else:
        try:
            df = _bajar(ticker)
            df.to_csv(f)
            time.sleep(0.25)
        except Exception as e:                       # ticker inexistente, 404...
            print(f"  FALLO {ticker}: {e}")
            return None
    s = df["adjclose"]
    s.index = pd.to_datetime(s.index, utc=True).tz_localize(None)
    return s[~s.index.duplicated(keep="last")].sort_index()


def panel(tickers: list[str], desde: str | None = None,
          min_anios: float = 0.0, refrescar: bool = False) -> pd.DataFrame:
    """
    Panel de precios con NaN donde el papel todavia no cotizaba.

    `min_anios` filtra tickers con poca historia ANTES de armar el panel, para
    no arrastrar columnas que nunca van a poder competir.
    """
    series = {}
    for t in tickers:
        s = serie(t, refrescar)
        if s is None or len(s) < 250:
            continue
        anios = (s.index[-1] - s.index[0]).days / 365.25
        if anios < min_anios:
            continue
        series[t] = s
    px = pd.DataFrame(series).sort_index()
    if desde:
        px = px[px.index >= desde]
    # se exige que al menos un papel cotice ese dia
    px = px.dropna(how="all")
    # huecos internos: se rellenan hacia adelante SOLO dentro del rango vivo del
    # papel (un feriado de un papel no es una baja). Antes del alta queda NaN.
    for c in px.columns:
        ini = px[c].first_valid_index()
        if ini is not None:
            px.loc[ini:, c] = px.loc[ini:, c].ffill()
    return px


if __name__ == "__main__":
    todos = DOW + AMPLIACION + list(REFERENCIAS)
    px = panel(todos)
    print(f"\n{len(px.columns)} tickers | {px.index[0].date()} -> {px.index[-1].date()}")
    inicio = {c: px[c].first_valid_index() for c in px.columns}
    tabla = pd.Series({c: v.year for c, v in inicio.items()}).sort_values()
    print(tabla.value_counts().sort_index())
