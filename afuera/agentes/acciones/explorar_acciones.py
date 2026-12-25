"""
ACCIONES INDIVIDUALES — la corrida amplia.

El hueco que llena: el proyecto probo ~1.600 estrategias sobre ETFs (6 a 22) y
sobre cripto. Nunca sobre acciones sueltas. Los factores clasicos de la
literatura (momentum, reversion, low-vol) estan documentados sobre CIENTOS de
acciones, no sobre un punado de ETFs, y la razon teorica es la DISPERSION
TRANSVERSAL: entre 112 acciones el mejor y el peor de un anio se separan mucho
mas que entre 6 ETFs, y un ranking solo puede extraer lo que la dispersion
ofrece.

Costos: 0,05% por lado (comision ~0 en brokers modernos + medio spread de una
accion liquida del S&P 100). Es casi el doble del 0,03% que uso la ronda de
ETFs, porque una accion individual tiene spread mas ancho que SPY.

Rebalanceo mensual (21 ruedas) como estandar de la literatura. El diario se
mide aparte, porque con 112 papeles el turnover explota y el costo se come todo.

Correr:  .venv/Scripts/python.exe -m afuera.agentes.acciones.explorar_acciones
"""

from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from afuera import lab
from afuera.agentes.acciones import mec_acciones as MA
from afuera.agentes.acciones import universo as U

warnings.filterwarnings("ignore")
SALIDA = Path(__file__).resolve().parent

COSTO = 0.0005          # 0,05% por lado — accion individual, no ETF
REBAL = 21              # mensual


def _run(close: pd.DataFrame, tw: pd.DataFrame, rebalance: int = REBAL,
         vol_target: float | None = None, cost_mult: float = 1.0,
         max_leverage: float = 1.0) -> tuple[pd.Series, dict]:
    curva, st = lab.simular(close, tw, rebalance=rebalance, vol_target=vol_target,
                            cost_mult=cost_mult, max_leverage=max_leverage,
                            cost_per_side=COSTO)
    m = lab.metricas(curva)
    anios = (close.index[-1] - close.index[0]).days / 365.25
    m["turnover_anual"] = st["turnover"] / anios
    m["costo_anual"] = st["turnover"] / anios * COSTO
    m["expo_media"] = st["expo_media"]
    return curva, m


def grid(close: pd.DataFrame, universo: str) -> list[dict]:
    filas = []
    t0 = time.time()

    def add(fam, nombre, tw, **kw):
        _, m = _run(close, tw, **kw)
        if np.isfinite(m.get("sharpe", np.nan)):
            filas.append({"universo": universo, "familia": fam, "config": nombre,
                          **{k: v for k, v in m.items()}})

    # ---- varas ------------------------------------------------------------
    add("vara", "hold EW universo", MA.hold_ew(close))
    add("vara", "hold EW universo (diario)", MA.hold_ew(close), rebalance=1)

    # ---- momentum transversal --------------------------------------------
    for lb in (21, 63, 126, 252):
        for skip in (0, 21):
            for k in (3, 5, 10, 20):
                for absol in (False, True):
                    nm = f"mom lb{lb} skip{skip} k{k}" + (" abs" if absol else "")
                    add("momentum", nm,
                        MA.momentum_xs(close, lb=lb, k=k, skip=skip, absoluto=absol))

    # ---- reversion --------------------------------------------------------
    for lb in (5, 21, 63):
        for k in (3, 5, 10, 20):
            add("reversion", f"rev lb{lb} k{k}", MA.reversion(close, lb=lb, k=k))

    # ---- low volatility ---------------------------------------------------
    for v in (63, 126, 252):
        for k in (5, 10, 20, 30):
            add("lowvol", f"lowvol w{v} k{k}", MA.low_vol(close, ventana=v, k=k))
    add("lowvol", "highvol w252 k10 (control)", MA.high_vol(close, 252, 10))
    for v in (60, 252):
        add("lowvol", f"invvol w{v}", MA.inv_vol(close, ventana=v))

    # ---- long-short -------------------------------------------------------
    for lb in (21, 126, 252):
        for skip in (0, 21):
            for k in (5, 10, 20):
                add("ls_mom", f"LS mom lb{lb} skip{skip} k{k}",
                    MA.momentum_ls(close, lb=lb, k=k, skip=skip))
    for lb in (5, 21):
        for k in (5, 10, 20):
            add("ls_rev", f"LS rev lb{lb} k{k}", MA.reversion_ls(close, lb=lb, k=k))

    # ---- combinaciones ----------------------------------------------------
    for pesos, et in (({"mom": 1.0, "lowvol": 1.0}, "mom+lowvol"),
                      ({"mom": 1.0, "lowvol": 0.5}, "mom+0.5lowvol"),
                      ({"mom": 1.0, "rev": 1.0}, "mom+rev"),
                      ({"mom": 1.0, "lowvol": 1.0, "rev": 0.5}, "mom+lowvol+rev")):
        for k in (5, 10, 20):
            add("combo", f"{et} k{k}", MA.combo_z(close, pesos, k=k))

    print(f"    {len(filas)} configs en {time.time() - t0:.0f}s")
    return filas


def main() -> int:
    px = U.cargar_todo()
    unis = U.universos(px)

    print("=" * 100)
    print("  ACCIONES INDIVIDUALES — corrida amplia")
    print("=" * 100)

    todo = []
    for nombre in ("DOW28", "LARGO", "ANCHO"):
        cols = unis[nombre]
        close = px[cols].dropna(how="all")
        ok = MA.elegibles(close, 252).sum(axis=1)
        print(f"\n  {nombre}: {len(cols)} papeles | {close.index[0].date()} -> "
              f"{close.index[-1].date()} | elegibles med {int(ok.median())}")
        todo += grid(close, nombre)

    df = pd.DataFrame(todo)
    df.to_csv(SALIDA / "exploracion_acciones.csv", index=False)

    print("\n" + "=" * 100)
    print("  TOP 25 POR SHARPE (todos los universos)")
    print("=" * 100)
    v = df.sort_values("sharpe", ascending=False).head(25).copy()
    for c in ("cagr", "max_dd", "vol", "costo_anual"):
        v[c] = (v[c] * 100).round(2)
    print(v[["universo", "familia", "config", "cagr", "sharpe", "max_dd", "vol",
             "calmar", "turnover_anual", "costo_anual"]].round(2).to_string(index=False))

    print("\n" + "=" * 100)
    print("  MEJOR DE CADA FAMILIA POR UNIVERSO (por Sharpe)")
    print("=" * 100)
    best = df.loc[df.groupby(["universo", "familia"])["sharpe"].idxmax()]
    v = best.copy()
    for c in ("cagr", "max_dd", "vol", "costo_anual"):
        v[c] = (v[c] * 100).round(2)
    print(v[["universo", "familia", "config", "cagr", "sharpe", "max_dd", "vol",
             "costo_anual"]].sort_values(["universo", "sharpe"], ascending=[True, False])
          .round(2).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
