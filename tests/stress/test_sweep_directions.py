"""
Tests del sweep direccional (10/06/2026): short_only en el generador de
senales de backtest y formato por-direccion de sweep_grid.yaml.

Por que importa: en los sweeps historicos el SHORT siempre corrio junto al
LONG, asi que un SHORT sin edge podia venir subsidiado por un LONG bueno.
short_only permite examinar cada lado por separado. Estos tests blindan que
cada flag genera SOLO las senales de su lado.
"""

import pandas as pd
import pytest

from src.signals.funding_rate.backtest import (
    compute_funding_signals_backtest,
    fit_funding_thresholds,
    classify_signals_in_window,
)
from tools.periodic.sweep import _load_sweep_grid, generate_configs


def _funding_df() -> pd.DataFrame:
    """Serie sintetica con extremos en ambos lados para 1 simbolo."""
    rows = []
    ts = pd.Timestamp("2026-01-01", tz="UTC")
    # 60 readings: mayormente neutrales, con colas negativas y positivas claras
    rates = ([0.0001] * 20) + ([-0.005] * 10) + ([0.0001] * 10) + ([0.006] * 10) + ([0.0001] * 10)
    for r in rates:
        rows.append({"symbol": "X/USDT:USDT", "timestamp": ts, "rate": r})
        ts += pd.Timedelta(hours=8)
    return pd.DataFrame(rows)


def test_long_only_no_genera_shorts():
    signals = compute_funding_signals_backtest(
        _funding_df(), lookback_readings=3,
        percentile_long=15, percentile_short=85, long_only=True,
    )
    assert signals, "el dataset sintetico deberia generar senales LONG"
    assert all(s["direction"] == "LONG" for s in signals)


def test_short_only_no_genera_longs():
    signals = compute_funding_signals_backtest(
        _funding_df(), lookback_readings=3,
        percentile_long=15, percentile_short=85, short_only=True,
    )
    assert signals, "el dataset sintetico deberia generar senales SHORT"
    assert all(s["direction"] == "SHORT" for s in signals)


def test_flags_mutuamente_excluyentes():
    thresholds = fit_funding_thresholds(_funding_df(), 3, 15, 85)
    with pytest.raises(ValueError):
        classify_signals_in_window(_funding_df(), thresholds,
                                   long_only=True, short_only=True)


def test_ambos_lados_sin_flags():
    signals = compute_funding_signals_backtest(
        _funding_df(), lookback_readings=3,
        percentile_long=15, percentile_short=85,
    )
    directions = {s["direction"] for s in signals}
    assert directions == {"LONG", "SHORT"}


def test_sweep_grid_yaml_formato_por_direccion():
    """El yaml real del repo parsea y colapsa la dimension irrelevante."""
    cfg = _load_sweep_grid()
    assert set(cfg["directions"]) <= {"long_only", "short_only", "both"}
    assert cfg["grids"], "tiene que haber al menos un grid por direccion"

    if "long_only" in cfg["grids"]:
        g = cfg["grids"]["long_only"]
        # La dimension irrelevante quedo colapsada a UN solo valor: no infla combos.
        assert len(g["percentile_short"]) == 1
        combos = generate_configs(g)
        assert len(combos) == (
            len(g["percentile_long"]) * len(g["lookback_readings"])
            * len(g["stop_loss_pct"]) * len(g["take_profit_pct"])
            * len(g["max_hold_hours"]) * len(g["min_hold_hours"])
        )

    if "short_only" in cfg["grids"]:
        assert len(cfg["grids"]["short_only"]["percentile_long"]) == 1
