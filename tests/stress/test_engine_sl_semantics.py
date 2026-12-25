"""
Blinda la paridad backtest vs bot vivo en la semantica de SL/TP vs min_hold.

El bot vivo (executor.check_exits) ejecuta el SL SIEMPRE, incluso durante el
min_hold; el TP solo despues del min_hold. Esa semantica esta blindada para el
bot vivo en tests/health/test_exit_logic.py. Hasta el 10/06/2026 el engine de
backtest hacia lo contrario (salteaba TODAS las velas del min_hold, SL incluido),
asi que el sweep optimizaba un bot que no existe. Estos tests garantizan que el
simulador y el bot real apliquen la misma regla — si alguien reintroduce el
`continue` antes del chequeo de SL, fallan.
"""

import pandas as pd
import pytest

from src.backtest.engine import BacktestConfig, _simulate_trades


def _candles(symbol: str, rows: list[tuple[str, float, float, float]]) -> pd.DataFrame:
    """rows: (timestamp_iso, high, low, close). open=close para simplificar."""
    return pd.DataFrame([
        {
            "symbol": symbol,
            "timestamp": pd.Timestamp(ts, tz="UTC"),
            "open": close,
            "high": high,
            "low": low,
            "close": close,
            "volume": 1000.0,
        }
        for ts, high, low, close in rows
    ])


def _config() -> BacktestConfig:
    return BacktestConfig(
        stake_amount=200.0,
        max_open_positions=2,
        stop_loss_pct=1.5,       # SL en 98.5 con entry 100
        take_profit_pct=10.0,    # TP en 110 con entry 100
        max_hold_hours=48.0,
        min_hold_hours=8.0,
    )


def _signal(symbol: str, ts: str) -> dict:
    return {
        "symbol": symbol,
        "timestamp": pd.Timestamp(ts, tz="UTC"),
        "direction": "LONG",
        "strength": 5.0,
        "cumulative_funding": -0.001,
    }


def test_sl_se_ejecuta_durante_min_hold():
    """El precio toca el SL a las 2h del entry (dentro del min_hold de 8h) y
    despues se recupera. El bot vivo cierra por SL — el backtest tiene que
    hacer lo mismo, no 'aguantar' la caida y salir por time_exit."""
    sym = "TEST/USDT:USDT"
    candles = _candles(sym, [
        ("2026-01-01 00:00", 100.5, 99.5, 100.0),   # entry candle (close=100)
        ("2026-01-01 01:00", 100.2, 99.0, 99.5),
        ("2026-01-01 02:00", 99.8, 97.0, 98.0),     # low toca el SL (98.5) a las 2h
        ("2026-01-01 03:00", 101.0, 98.0, 100.5),   # recupera
    ] + [
        (f"2026-01-01 {h:02d}:00", 101.0, 99.5, 100.0) for h in range(4, 24)
    ] + [
        (f"2026-01-02 {h:02d}:00", 101.0, 99.5, 100.0) for h in range(0, 24)
    ] + [
        ("2026-01-03 04:00", 101.0, 99.5, 100.0),
    ])
    signals = [
        _signal(sym, "2026-01-01 23:30"),  # placeholder: fuerza el chequeo de exits
        _signal(sym, "2026-01-03 03:00"),
    ]
    # La senal real es la primera cronologicamente: entra en la candle siguiente.
    signals.insert(0, _signal(sym, "2025-12-31 23:30"))

    trades = _simulate_trades(signals, candles, _config())
    sl_trades = [t for t in trades if t["exit_reason"] == "stop_loss"]
    assert sl_trades, f"esperaba un cierre por stop_loss, hubo: {[t['exit_reason'] for t in trades]}"
    t = sl_trades[0]
    assert t["exit_price"] == pytest.approx(98.5)
    # El cierre tiene que ser en la candle de las 02:00 (cuando toco el SL), no despues.
    assert pd.Timestamp(t["exit_time"]).hour == 2


def test_tp_NO_se_ejecuta_durante_min_hold():
    """El precio toca el TP a las 2h (dentro del min_hold). El TP debe esperar
    al min_hold — recien se ejecuta cuando vuelve a tocarlo despues de las 8h."""
    sym = "TEST/USDT:USDT"
    candles = _candles(sym, [
        ("2026-01-01 00:00", 100.5, 99.5, 100.0),    # entry candle
        ("2026-01-01 01:00", 105.0, 99.9, 104.0),
        ("2026-01-01 02:00", 111.0, 103.0, 108.0),   # high toca TP (110) a las 2h — NO debe cerrar
        ("2026-01-01 03:00", 109.0, 105.0, 106.0),
    ] + [
        (f"2026-01-01 {h:02d}:00", 108.0, 104.0, 106.0) for h in range(4, 9)
    ] + [
        ("2026-01-01 09:00", 111.5, 106.0, 110.5),   # vuelve a tocar TP a las 9h (>= min_hold)
        ("2026-01-01 10:00", 110.0, 108.0, 109.0),
        ("2026-01-01 23:00", 110.0, 108.0, 109.0),
    ])
    signals = [
        _signal(sym, "2025-12-31 23:30"),
        _signal(sym, "2026-01-01 22:00"),  # placeholder: fuerza el chequeo de exits
    ]

    trades = _simulate_trades(signals, candles, _config())
    tp_trades = [t for t in trades if t["exit_reason"] == "take_profit"]
    assert tp_trades, f"esperaba un take_profit, hubo: {[t['exit_reason'] for t in trades]}"
    t = tp_trades[0]
    assert t["exit_price"] == pytest.approx(110.0)
    # Tiene que cerrar a las 09:00 (primer toque DESPUES del min_hold), no a las 02:00.
    assert pd.Timestamp(t["exit_time"]).hour == 9
