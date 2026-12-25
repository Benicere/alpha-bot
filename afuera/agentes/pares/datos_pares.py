"""
Carga de precios para el estudio de pares.

Reusa el cache compartido de `afuera/data/` cuando el ticker ya esta bajado (no
tiene sentido volver a golpear a Yahoo por SPY), y guarda los tickers nuevos en
`afuera/agentes/pares/data/` para no escribir fuera de esta carpeta.

Precios AJUSTADOS (adjclose): dividendos reinvertidos. Para un estudio de pares
esto NO es cosmetico — KO rinde ~3% de dividendo y PG ~2,5%; el spread entre
precios sin ajustar tendria una deriva puramente contable de ~0,5% anual que se
confundiria con la reversion a la media.
"""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

AQUI = Path(__file__).resolve().parent
CACHE_LOCAL = AQUI / "data"
CACHE_COMPARTIDO = AQUI.parents[1] / "data"
CACHE_LOCAL.mkdir(exist_ok=True)

HEADERS = {"User-Agent": "Mozilla/5.0"}
URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{t}"
       "?period1=0&period2=9999999999&interval=1d&events=div%2Csplit")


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
        print(f"  AVISO {ticker}: sin adjclose, se usa close")
        df["adjclose"] = df["close"]
    return df.dropna(subset=["adjclose"]).set_index("date")


def _archivo(ticker: str) -> Path:
    nombre = f"{ticker.replace('^', '_')}.csv"
    compartido = CACHE_COMPARTIDO / nombre
    if compartido.exists():
        return compartido
    return CACHE_LOCAL / nombre


def serie(ticker: str) -> pd.Series:
    f = _archivo(ticker)
    if not f.exists():
        print(f"  bajando {ticker} ...")
        df = _bajar(ticker)
        df.to_csv(f)
        time.sleep(0.8)
    else:
        df = pd.read_csv(f, index_col=0, parse_dates=True)
    s = df["adjclose"]
    s.index = pd.to_datetime(s.index, utc=True).tz_localize(None)
    return s.sort_index()


def cargar(tickers) -> pd.DataFrame:
    """Precios alineados: solo dias en que TODOS cotizaron."""
    px = pd.DataFrame({t: serie(t) for t in tickers}).sort_index()
    return px.dropna(how="any")
