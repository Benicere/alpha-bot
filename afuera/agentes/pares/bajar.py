import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from afuera.agentes.pares.datos_pares import serie

NUEVOS = ["IVV", "USL", "EWA", "EWC", "EWZ", "EWW",
          "KO", "PG", "PEP", "JPM", "GS", "XOM", "CVX", "MRK", "PFE",
          "VZ", "T", "HD", "WMT", "LOW", "CAT", "MMM", "IBM", "INTC",
          "MA", "V", "UPS", "FDX", "GDX", "BAC", "WFC", "CVS", "WBA",
          "DAL", "LUV", "F", "GM", "AMD", "NVDA", "COP", "SLB", "TGT",
          "MCD", "YUM", "UNH", "CI", "SO", "DUK", "NEM", "AEM"]
for t in NUEVOS:
    try:
        s = serie(t)
        print(f"{t:6s} {len(s):6d} filas  {s.index[0].date()} -> {s.index[-1].date()}")
    except Exception as e:
        print(f"{t:6s} FALLO: {e}")
