"""Baja y audita el universo de volatilidad. Corre esto primero."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
import pandas as pd
from afuera.datos import cargar, DIR

TICKERS = {
    "^VIX": "VIX 30d", "^VIX3M": "VIX 3m", "^VIX9D": "VIX 9d",
    "^VVIX": "vol del VIX", "^VXN": "VIX del Nasdaq",
    "VXX": "long vol ETN", "VIXY": "long vol ETF", "SVXY": "short vol ETF",
    "UVXY": "long vol 1.5x", "SPY": "S&P500", "TLT": "bonos 20a", "QQQ": "Nasdaq",
}

if __name__ == "__main__":
    for t in TICKERS:
        try:
            px = cargar({t: ""})
            print(f"{t:8s} {len(px):6d} dias  {px.index[0].date()} -> {px.index[-1].date()}")
        except Exception as e:
            print(f"{t:8s} FALLO: {e}")
