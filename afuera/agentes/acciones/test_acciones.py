"""
Tests del cableado. Existen por la leccion mas cara del proyecto: un backtest
que se parece al validado pero no lo es, miente sin avisar. Ya paso seis veces
(el SL del min_hold, el funding predicho, los SHORTs fantasma, el universo del
carry, el vol targeting que cancelaba el apalancamiento, y el `min_n` de este
mismo modulo que ponia en cero toda cartera concentrada).

Correr:  .venv/Scripts/python.exe -m pytest afuera/agentes/acciones/test_acciones.py -q
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from afuera import lab
from afuera.agentes.acciones import mec_acciones as MA


def _panel(n=1500, m=20, seed=0):
    idx = pd.bdate_range("2000-01-01", periods=n)
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0004, 0.02, (n, m))
    return pd.DataFrame(np.cumprod(1 + r, axis=0), index=idx,
                        columns=[f"S{i}" for i in range(m)])


def test_sin_look_ahead():
    """Cambiar el futuro no puede cambiar un peso del pasado."""
    px = _panel()
    corte = px.index[1000]
    anterior = px.index[999]
    px2 = px.copy()
    px2.loc[corte:] *= 3.0                       # el futuro cambia radicalmente
    for f in (lambda c: MA.momentum_xs(c, 252, 5, 21),
              lambda c: MA.reversion(c, 21, 5),
              lambda c: MA.low_vol(c, 252, 5),
              lambda c: MA.momentum_ls(c, 252, 5, 21),
              lambda c: MA.combo_z(c, {"mom": 1.0, "lowvol": 1.0}, 5)):
        a, b = f(px), f(px2)
        # hasta el dia ANTERIOR: el peso de `corte` si puede usar el precio de
        # `corte` (la senial de t se aplica al retorno de t+1), asi que
        # compararlo seria exigir de mas.
        assert np.allclose(a.loc[:anterior].values, b.loc[:anterior].values), f


def test_pesos_bien_formados():
    px = _panel()
    for k in (3, 5, 10):
        w = MA.momentum_xs(px, 252, k, 21)
        activo = w[w.sum(axis=1) > 0]
        assert np.allclose(activo.sum(axis=1), 1.0)
        assert (activo > 0).sum(axis=1).max() == k
    ls = MA.momentum_ls(px, 252, 5, 21)
    activo = ls[ls.abs().sum(axis=1) > 0]
    assert np.allclose(activo.sum(axis=1), 0.0, atol=1e-12)      # neutral
    assert np.allclose(activo.abs().sum(axis=1), 1.0)            # bruto 1


def test_universo_chico_no_opera():
    """Con menos papeles que `min_n` elegibles el dia queda en efectivo."""
    px = _panel(m=5)
    w = MA.momentum_xs(px, 252, 3, 21, min_n=10)
    assert w.abs().sum().sum() == 0.0
    w = MA.momentum_xs(px, 252, 3, 21, min_n=5)
    assert w.abs().sum().sum() > 0.0


def test_hold_ew_reproduce_el_promedio():
    """El reparto igual sin costos = promedio de retornos (rebalanceo diario)."""
    px = _panel(m=10)
    px = px.iloc[300:]                                    # saltar el warmup
    w = MA.hold_ew(px, min_hist=1)
    curva, _ = lab.simular(px, w, rebalance=1, cost_per_side=0.0)
    esperado = (1 + px.pct_change().fillna(0).mean(axis=1)).cumprod()
    assert abs(curva.iloc[-1] / esperado.iloc[-1] - 1) < 0.02


def test_el_costo_crece_con_el_turnover():
    px = _panel()
    w = MA.momentum_xs(px, 21, 3, 0)
    a, sa = lab.simular(px, w, rebalance=1, cost_per_side=0.0005)
    b, sb = lab.simular(px, w, rebalance=21, cost_per_side=0.0005)
    assert sa["turnover"] > sb["turnover"]
    c0, _ = lab.simular(px, w, rebalance=1, cost_per_side=0.0)
    assert c0.iloc[-1] > a.iloc[-1]


def test_papel_que_no_cotiza_no_entra():
    """Una columna con NaN al principio no puede recibir peso antes de existir."""
    px = _panel(m=15)
    px.iloc[:800, 0] = np.nan
    for f in (lambda c: MA.momentum_xs(c, 252, 5, 21),
              lambda c: MA.low_vol(c, 252, 5),
              lambda c: MA.hold_ew(c)):
        w = f(px)
        assert w.iloc[:800, 0].abs().sum() == 0.0


if __name__ == "__main__":
    for nombre, fn in list(globals().items()):
        if nombre.startswith("test_"):
            fn()
            print(f"  OK  {nombre}")
    print("todos los tests pasan")
