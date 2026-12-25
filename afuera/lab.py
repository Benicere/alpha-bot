"""
AFUERA — el motor, con los parámetros de mercados tradicionales.

Desde el 09/09/2026 esto es un ENVOLTORIO: la lógica vive en
`tools/analysis/simlab.py`, que es la fuente única (Mandamiento 1). Acá solo se
fijan las dos constantes que el mercado impone y que están declaradas en el
pre-registro:

  - **252 días hábiles** por año en vez de 365. Las bolsas cierran fines de
    semana y feriados; anualizar con 365 inflaría la volatilidad ~20% y
    desinflaría el Sharpe en la misma proporción.
  - **0,03% por lado** en vez de 0,07%. Comisión ~0 en brokers modernos más
    medio spread de un ETF líquido (SPY cotiza con 1 centavo sobre ~$600).

Antes esto era una copia de 161 líneas del motor del patio de recreo. Cuatro
copias del mismo motor eran cuatro oportunidades de divergir en silencio, que es
exactamente el bug que apareció seis veces en el proyecto.
`tests/test_simlab_paridad.py` verifica que este envoltorio siga dando idéntico.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.analysis import simlab

TRADING_DAYS = 252
COST_PER_SIDE = 0.0003


def simular(close: pd.DataFrame, target_w: pd.DataFrame, rebalance: int = 1,
            cost_mult: float = 1.0, vol_target: float | None = None,
            vol_window: int = 60, max_leverage: float = 1.0,
            trading_days: int = TRADING_DAYS,
            cost_per_side: float = COST_PER_SIDE) -> tuple[pd.Series, dict]:
    """Ver `simlab.simular`. Acá solo cambian los defaults."""
    return simlab.simular(close, target_w, rebalance=rebalance,
                          cost_mult=cost_mult, vol_target=vol_target,
                          vol_window=vol_window, max_leverage=max_leverage,
                          trading_days=trading_days, costos=cost_per_side)


def metricas(curve: pd.Series, trading_days: int = TRADING_DAYS) -> dict:
    return simlab.metricas(curve, trading_days=trading_days)


def bootstrap(curve: pd.Series, n_runs: int = 5000, horizon: int = 252,
              block: int = 21, seed: int = 42) -> dict:
    """Idem, con horizonte y bloque en días hábiles."""
    return simlab.bootstrap(curve, n_runs=n_runs, horizon=horizon,
                            block=block, seed=seed)


def walk_forward(close: pd.DataFrame, target_w: pd.DataFrame,
                 ventana_dias: int = 252, **kw) -> dict:
    """
    Parte la curva en ventanas contiguas y mide cuántas son positivas.

    No hay entrenamiento que separar —estas mecánicas no ajustan parámetros a
    los datos—, así que el walk-forward acá responde una pregunta más honesta:
    si hubieras empezado en cualquier momento, ¿cuántas veces habrías terminado
    el año en verde?

    Vive acá y no en `simlab` porque es una pregunta de esta exploración, no una
    capacidad del motor.
    """
    curva, _ = simular(close, target_w, **kw)
    rets = curva.pct_change().dropna()
    ventanas = []
    for ini in range(0, len(rets) - ventana_dias, ventana_dias):
        tramo = rets.iloc[ini:ini + ventana_dias]
        ventanas.append(float((1 + tramo).prod() - 1))
    if not ventanas:
        return {}
    v = np.array(ventanas)
    return {"n_ventanas": len(v), "pct_positivas": float((v > 0).mean()),
            "mediana": float(np.median(v)), "peor": float(v.min()),
            "mejor": float(v.max())}
