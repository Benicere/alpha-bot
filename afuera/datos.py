"""
Descarga y cachea precios de Yahoo Finance. Sin API key, sin dependencias nuevas.

Se usa `requests` contra el endpoint de charts en vez de instalar yfinance: es
una sola llamada por ticker y no agrega una dependencia al proyecto por una
exploración.

Los precios son AJUSTADOS por dividendos y splits (adjclose). Para un ETF de
bonos o de acciones eso NO es cosmético: TLT paga ~4% anual en cupones e IEF
~3%. Backtestear con el precio sin ajustar le restaría a la estrategia todo el
rendimiento que efectivamente cobra, y haría ver a los bonos como un activo
que no rinde. Es el equivalente de mirar el precio del perpetuo ignorando el
funding.

El cache es a disco (CSV) porque los datos históricos no cambian: bajar 20 años
de seis ETFs una vez y releerlos evita golpear Yahoo en cada corrida.
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

DIR = Path(__file__).resolve().parent / "data"
DIR.mkdir(exist_ok=True)

HEADERS = {"User-Agent": "Mozilla/5.0"}
URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{t}"
       "?period1=0&period2=9999999999&interval=1d&events=div%2Csplit")

# El universo del pre-registro: seis clases que historicamente no se mueven
# juntas. NO se toca sin re-firmar el registro.
UNIVERSO = {
    "SPY": "Acciones EE.UU.",
    "EFA": "Acciones internacionales",
    "IEF": "Bonos Tesoro 7-10a",
    "TLT": "Bonos Tesoro 20a+",
    "GLD": "Oro",
    "DBC": "Commodities",
}

# Referencias para las varas de comparacion y contexto (no son el universo).
EXTRA = {"BTC-USD": "Bitcoin", "^GSPC": "S&P 500 indice"}


def _bajar(ticker: str) -> pd.DataFrame:
    r = requests.get(URL.format(t=ticker), timeout=30, headers=HEADERS)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]

    ts = res["timestamp"]
    quote = res["indicators"]["quote"][0]
    df = pd.DataFrame({
        "date": pd.to_datetime(ts, unit="s", utc=True).normalize(),
        "close": quote["close"],
        "volume": quote.get("volume"),
    })

    # adjclose incluye dividendos reinvertidos; si Yahoo no lo manda (raro),
    # se cae a close y se avisa, en vez de mezclar series silenciosamente.
    adj = res["indicators"].get("adjclose")
    if adj and adj[0].get("adjclose"):
        df["adjclose"] = adj[0]["adjclose"]
    else:
        print(f"  AVISO {ticker}: sin adjclose, se usa close (sin dividendos)")
        df["adjclose"] = df["close"]

    return df.dropna(subset=["adjclose"]).set_index("date")


def cargar(tickers: dict[str, str] | None = None,
           refrescar: bool = False) -> pd.DataFrame:
    """
    Devuelve un DataFrame de precios ajustados: filas = fechas, columnas = ticker.

    Solo se conservan los días en que TODOS los activos cotizaron. Alinear por
    fecha es un invariante, no una comodidad: si un activo tiene un feriado que
    otro no, las señales se calcularían contra días distintos — el mismo error
    silencioso contra el que `core.decide()` avisa a los gritos.
    """
    tickers = tickers or UNIVERSO
    series = {}
    for t in tickers:
        f = DIR / f"{t.replace('^', '_')}.csv"
        if f.exists() and not refrescar:
            df = pd.read_csv(f, index_col=0, parse_dates=True)
        else:
            print(f"  bajando {t} ...")
            df = _bajar(t)
            df.to_csv(f)
            time.sleep(1.0)          # no martillar a Yahoo
        series[t] = df["adjclose"]

    precios = pd.DataFrame(series).sort_index()
    precios.index = pd.to_datetime(precios.index, utc=True).tz_localize(None)
    return precios.dropna(how="any")


if __name__ == "__main__":
    px = cargar({**UNIVERSO, **EXTRA})
    print(f"\n{len(px)} días comunes | {px.index[0].date()} -> {px.index[-1].date()}")
    print(px.tail(3).round(2))
