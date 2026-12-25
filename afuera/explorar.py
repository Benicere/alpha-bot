"""
AFUERA — exploración libre. Muchas mecánicas, muchos universos, sin filtro previo.

Segundo intento, después de que el autor señalara —con razón— que la primera
corrida fue tímida: 3 mecánicas long-only sobre 6 activos, autolimitada por un
marco conceptual que sirve para descartar, no para explorar.

Acá se prueba todo lo que quedó afuera y se deja que los datos hablen. Es el
equivalente del `patio_de_recreo` de cripto: rienda suelta primero, validación
con pre-registro después. Lo que salga de acá es CANDIDATO, no hallazgo.

Correr:  .venv/Scripts/python.exe -m afuera.explorar
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from afuera import lab
from afuera import mecanicas as M
from afuera.datos import cargar

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

# --------------------------------------------------------------- universos --
# Cada uno es una apuesta distinta sobre DÓNDE puede haber algo. Se corren
# todos contra todo, que es justamente lo que la primera pasada no hizo.
UNIVERSOS = {
    "clases": ["SPY", "EFA", "IEF", "TLT", "GLD", "DBC"],
    "clases+": ["SPY", "EFA", "EEM", "IEF", "TLT", "TIP", "LQD", "HYG",
                "GLD", "SLV", "DBC", "VNQ"],
    "sectores": ["XLE", "XLF", "XLK", "XLV", "XLP", "XLU", "XLI", "XLB", "XLY"],
    "indices_us": ["SPY", "QQQ", "IWM"],
    "global": ["SPY", "EFA", "EEM", "EWJ", "FXI"],
    "bonos": ["SHY", "IEF", "TLT", "LQD", "HYG", "TIP"],
    "materias": ["GLD", "SLV", "DBC", "USO", "DBA"],
    "monedas": ["UUP", "FXE", "FXY"],
    "todo": ["SPY", "QQQ", "IWM", "EFA", "EEM", "XLE", "XLF", "XLK", "XLV",
             "XLU", "SHY", "IEF", "TLT", "LQD", "HYG", "TIP", "GLD", "SLV",
             "DBC", "USO", "VNQ", "UUP"],
}

VIX = "^VIX"


def construir(close: pd.DataFrame, uni: str, vix: pd.Series) -> dict:
    """Todas las mecánicas para un universo dado."""
    c = close
    n = len(c.columns)
    cfg: dict[str, pd.DataFrame] = {}

    # --- benchmarks (el listón) ---
    cfg["hold equal"] = M.hold(c)
    if "SPY" in c.columns:
        cfg["hold SPY"] = M.hold(c, ["SPY"])
    if {"SPY", "TLT"} <= set(c.columns):
        cfg["60/40"] = M.pesos_fijos(c, {"SPY": 0.6, "TLT": 0.4})

    # --- tendencia ---
    for v in (50, 100, 200):
        cfg[f"trend{v}"] = M.trend(c, v)
    cfg["trend_multi"] = M.trend_multi(c)
    for v in (20, 50, 100):
        cfg[f"breakout{v}"] = M.breakout(c, v)

    # --- momentum transversal ---
    for lb, et in ((21, "1m"), (63, "3m"), (126, "6m"), (252, "12m")):
        for k in (1, 2, 3, max(1, n // 3), max(1, n // 2)):
            if k > n:
                continue
            cfg[f"momXS {et} k{k}"] = M.momentum_xs(c, lb, k)
    # long-short: solo tiene sentido con universo grande
    if n >= 5:
        for lb, et in ((63, "3m"), (126, "6m"), (252, "12m")):
            for k in (2, max(2, n // 4)):
                cfg[f"momLS {et} k{k}"] = M.momentum_ls(c, lb, k)

    # --- reversión ---
    for lb, et in ((3, "3d"), (5, "5d"), (10, "10d"), (21, "1m")):
        for k in (1, 2, max(1, n // 3)):
            if k > n:
                continue
            cfg[f"rev {et} k{k}"] = M.reversion(c, lb, k)
    for u in (-0.03, -0.05, -0.10):
        cfg[f"rev_vs_ma {int(u*100)}%"] = M.reversion_vs_media(c, 200, u)

    # --- riesgo ---
    cfg["riskparity"] = M.risk_parity(c)
    cfg["riskparity+trend"] = M.paridad_con_trend(c)
    for k in (3, max(2, n // 2)):
        if k <= n:
            cfg[f"minvar k{k}"] = M.min_varianza(c, 120, k)

    # --- carry de curva (solo donde hay bonos) ---
    if {"TLT", "SHY"} <= set(c.columns):
        cfg["carry_curva"] = M.carry_curva(c)

    # --- señales externas sobre las dos mejores bases ---
    base_trend = cfg["trend200"]
    base_hold = cfg["hold equal"]
    for umbral in (20, 25):
        cfg[f"trend200 VIX<{umbral}"] = M.filtro_volatilidad(c, base_trend, vix, umbral)
        cfg[f"hold VIX>{umbral}"] = M.filtro_volatilidad(c, base_hold, vix, umbral,
                                                         invertir=True)
    cfg["hold fin_de_mes"] = M.estacionalidad_fin_de_mes(c, base_hold)
    cfg["trend200 fin_de_mes"] = M.estacionalidad_fin_de_mes(c, base_trend)

    # --- ensembles ---
    cfg["ens trend+rp"] = M.ensemble(cfg["trend200"], cfg["riskparity"])
    if "momXS 6m k3" in cfg:
        cfg["ens trend+mom"] = M.ensemble(cfg["trend200"], cfg["momXS 6m k3"])
        cfg["ens trend+mom+rp"] = M.ensemble(cfg["trend200"], cfg["momXS 6m k3"],
                                             cfg["riskparity"])
    if "rev 5d k2" in cfg:
        cfg["ens trend+rev"] = M.ensemble(cfg["trend200"], cfg["rev 5d k2"])

    return cfg


def main() -> int:
    print("=" * 100)
    print("  AFUERA — EXPLORACIÓN LIBRE (candidatos, no hallazgos)")
    print("=" * 100)

    todos = sorted({t for u in UNIVERSOS.values() for t in u} | {VIX})
    print(f"\nBajando {len(todos)} series...")
    px_all = cargar({t: t for t in todos})
    vix = px_all[VIX]
    print(f"Rango común: {px_all.index[0].date()} -> {px_all.index[-1].date()} "
          f"({len(px_all)} ruedas)")

    filas = []
    for uni, tickers in UNIVERSOS.items():
        # Cada universo usa su propio rango: recortar todo al más corto
        # desperdiciaría 10 años de historia por culpa de un ETF joven.
        close = cargar({t: t for t in tickers}).dropna(how="any")
        v = vix.reindex(close.index).ffill()
        años = (close.index[-1] - close.index[0]).days / 365.25
        cfgs = construir(close, uni, v)
        print(f"  {uni:12s} {len(close.columns)} activos | {años:4.1f} años | "
              f"{len(cfgs)} configs")

        for nombre, tw in cfgs.items():
            for vt in (None, 0.10, 0.15):
                if nombre.startswith(("hold", "60/40")) and vt is not None:
                    continue
                et = nombre if vt is None else f"{nombre} vt{int(vt*100)}"
                # Long-short y apalancado pueden pasar de 1.0 de exposición:
                # se les permite hasta 1.0 igual (cap del motor) salvo el
                # experimento explícito de apalancamiento, más abajo.
                curva, st = lab.simular(close, tw, vol_target=vt)
                m = lab.metricas(curva)
                if not np.isfinite(m.get("sharpe", np.nan)):
                    continue
                filas.append({"universo": uni, "estrategia": et, "años": round(años, 1),
                              **m, "expo": st["expo_media"]})

    df = pd.DataFrame(filas)
    df.to_csv(SALIDA / "exploracion.csv", index=False)

    # ------------------------------------------------------------- reporte
    def mostrar(d: pd.DataFrame, titulo: str, n: int = 15):
        print("\n" + "=" * 100)
        print(f"  {titulo}")
        print("=" * 100)
        v = d.head(n)[["universo", "estrategia", "años", "cagr", "sharpe",
                       "max_dd", "calmar", "expo"]].copy()
        for c in ("cagr", "max_dd", "expo"):
            v[c] = (v[c] * 100).round(1)
        v["sharpe"] = v["sharpe"].round(2)
        v["calmar"] = v["calmar"].round(2)
        print(v.to_string(index=False))

    print(f"\n\nTOTAL DE CORRIDAS: {len(df)}")

    mostrar(df.sort_values("sharpe", ascending=False), "TOP 15 POR SHARPE")
    mostrar(df.sort_values("calmar", ascending=False), "TOP 15 POR CALMAR (retorno / peor caída)")
    mostrar(df[df.cagr > 0.10].sort_values("sharpe", ascending=False),
            "TOP 15 POR SHARPE, entre las que dan CAGR > 10%")

    # Las varas, para tener presente contra qué se compara
    print("\n" + "=" * 100)
    print("  LAS VARAS (no hacer nada)")
    print("=" * 100)
    varas = df[df.estrategia.isin(["hold SPY", "60/40", "hold equal"])]
    v = varas[["universo", "estrategia", "años", "cagr", "sharpe", "max_dd"]].copy()
    for c in ("cagr", "max_dd"):
        v[c] = (v[c] * 100).round(1)
    v["sharpe"] = v["sharpe"].round(2)
    print(v.sort_values("sharpe", ascending=False).to_string(index=False))

    print(f"\n\nTabla completa: afuera/exploracion.csv ({len(df)} filas)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
