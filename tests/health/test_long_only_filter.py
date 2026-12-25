"""
Tests del filtro long-only del signal_loop.

Por que existe:
El 04/06/2026 se agrego un filtro en signal_loop que descarta señales SHORT
cuando config tiene `long_only: true`. El SHORT no aporta edge estable (sweep);
sacarlo subio el PF de ~1.33 a ~1.75. Estos tests fijan que el filtro deje pasar
SOLO las LONG y que sin el flag no filtre nada.

Se testea la logica del filtro de forma aislada (sin DB ni async): es la misma
list comprehension que vive en signal_cycle.
"""
import sys
from datetime import datetime, timezone, UTC
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from src.signals.base import Direction, Signal


def _sig(symbol, direction):
    return Signal(
        symbol=symbol, timestamp=datetime.now(UTC),
        signal_type="funding_rate", direction=direction, strength=0.5,
    )


def _apply_long_only(signals, long_only: bool):
    """Replica exacta del filtro en signal_loop.signal_cycle."""
    if long_only:
        return [s for s in signals if s.direction.value == "LONG"]
    return signals


def test_long_only_descarta_los_short():
    signals = [
        _sig("BTC/USDT:USDT", Direction.LONG),
        _sig("ETH/USDT:USDT", Direction.SHORT),
        _sig("CRV/USDT:USDT", Direction.LONG),
        _sig("XRP/USDT:USDT", Direction.SHORT),
    ]
    out = _apply_long_only(signals, long_only=True)
    assert len(out) == 2
    assert all(s.direction.value == "LONG" for s in out)
    assert {s.symbol for s in out} == {"BTC/USDT:USDT", "CRV/USDT:USDT"}


def test_sin_flag_no_filtra_nada():
    signals = [
        _sig("BTC/USDT:USDT", Direction.LONG),
        _sig("ETH/USDT:USDT", Direction.SHORT),
    ]
    out = _apply_long_only(signals, long_only=False)
    assert len(out) == 2


def test_long_only_con_solo_short_devuelve_vacio():
    signals = [_sig("ETH/USDT:USDT", Direction.SHORT)]
    assert _apply_long_only(signals, long_only=True) == []


def test_long_only_con_solo_long_pasa_todo():
    signals = [
        _sig("BTC/USDT:USDT", Direction.LONG),
        _sig("CRV/USDT:USDT", Direction.LONG),
    ]
    assert len(_apply_long_only(signals, long_only=True)) == 2
