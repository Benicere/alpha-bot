"""
Tests del filtro de confirmacion por OI (EXP-02, 11/06/2026).

Propiedades:
- Señal con OI creciendo >= umbral pasa; por debajo, se descarta.
- Señal sin dato de OI (par ausente, o gap de datos) se descarta — el
  pre-registro exige no operar a ciegas.
- El punto "hace 24h" tolera hasta 2h de gap; mas que eso, descarta.
"""

import numpy as np
import pandas as pd

from tools.periodic.sweep import _apply_oi_filter

SYM = "BTC/USDT:USDT"
H_NS = 3_600_000_000_000


def _lookup(oi_now: float, oi_prev: float, hours: int = 30) -> dict:
    """OI horario plano en oi_prev que salta a oi_now en la ultima hora."""
    base = pd.Timestamp("2024-01-10", tz="UTC").value
    ts = np.array([base + i * H_NS for i in range(hours)], dtype=np.int64)
    oi = np.full(hours, oi_prev, dtype=np.float64)
    oi[-1] = oi_now
    return {SYM: (ts, oi)}


def _sig(hours_after_base: int = 29) -> dict:
    base = pd.Timestamp("2024-01-10", tz="UTC")
    return {"symbol": SYM, "timestamp": base + pd.Timedelta(hours=hours_after_base),
            "direction": "SHORT", "strength": 1.0}


def test_growing_oi_passes_threshold():
    lk = _lookup(oi_now=110.0, oi_prev=100.0)  # +10%
    assert _apply_oi_filter([_sig()], lk, 5.0) == [_sig()]


def test_flat_oi_fails_positive_threshold_but_passes_zero():
    lk = _lookup(oi_now=100.0, oi_prev=100.0)  # 0%
    assert _apply_oi_filter([_sig()], lk, 2.0) == []
    assert _apply_oi_filter([_sig()], lk, 0.0) == [_sig()]


def test_falling_oi_fails_even_zero_threshold():
    lk = _lookup(oi_now=90.0, oi_prev=100.0)  # -10%
    assert _apply_oi_filter([_sig()], lk, 0.0) == []


def test_symbol_without_oi_data_is_discarded():
    assert _apply_oi_filter([_sig()], {}, 0.0) == []


def test_stale_oi_now_is_discarded():
    # Ultimo punto de OI 5 horas antes de la señal (> tolerancia 1h)
    lk = _lookup(oi_now=120.0, oi_prev=100.0, hours=25)
    assert _apply_oi_filter([_sig(hours_after_base=29)], lk, 0.0) == []
