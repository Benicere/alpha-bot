"""
Tests del modo percentil POR PAR (EXP-01, 11/06/2026).

Propiedades que garantizan:
- fit_funding_thresholds(per_pair=True) calcula thresholds POR SIMBOLO y cada
  uno refleja la distribucion propia del par (un par "ruidoso" y uno "quieto"
  obtienen varas distintas).
- La hipotesis central del experimento es testeable: un par de magnitudes
  chicas que el pool GLOBAL deja invisible (sus extremos nunca cruzan la vara
  global dominada por los pares ruidosos) SI genera señales contra su propia
  historia.
- Anti-leakage: un simbolo sin historia suficiente en train NO opera en test
  (no hay entrada en by_symbol -> cero señales), aunque tenga datos en test.
- long_only / short_only se respetan igual que en modo global.
- El guard de pool minimo (90 cumulatives) saltea pares con poca historia.
"""

import pandas as pd
import pytest

from src.signals.funding_rate.backtest import (
    fit_funding_thresholds,
    classify_signals_in_window,
    compute_funding_signals_backtest,
)


def _make_funding_df(start: str, end: str, symbol_amps: dict[str, float]) -> pd.DataFrame:
    """Funding sintetico cada 8h; cada simbolo oscila con SU amplitud."""
    timestamps = pd.date_range(start=start, end=end, freq="8h", tz="UTC")
    rows = []
    for sym, amp in symbol_amps.items():
        for i, ts in enumerate(timestamps):
            rate = amp * (((i + len(sym)) % 13) - 6) / 6.0
            rows.append({"symbol": sym, "timestamp": ts, "rate": rate})
    return pd.DataFrame(rows)


LOUD = "LOUD/USDT:USDT"
QUIET = "QUIET/USDT:USDT"


def test_per_pair_fit_returns_by_symbol_with_own_thresholds():
    """Cada simbolo recibe su propia vara, y las varas difieren segun amplitud."""
    df = _make_funding_df("2024-01-01", "2024-12-31", {LOUD: 0.01, QUIET: 0.00001})
    thr = fit_funding_thresholds(df, lookback_readings=3,
                                 percentile_long=10, percentile_short=90,
                                 per_pair=True)
    assert thr["per_pair"] is True
    assert set(thr["by_symbol"]) == {LOUD, QUIET}
    # La vara del par ruidoso es ordenes de magnitud mas extrema que la del quieto
    assert abs(thr["by_symbol"][LOUD]["p_long"]) > abs(thr["by_symbol"][QUIET]["p_long"]) * 100
    # Campos globales anulados a proposito (fallo ruidoso si un caller viejo los usa)
    assert thr["p_long"] is None
    assert len(thr["sorted_pool"]) == 0


def test_quiet_symbol_invisible_globally_but_visible_per_pair():
    """La hipotesis del experimento: el pool global tapa al par quieto."""
    df = _make_funding_df("2024-01-01", "2024-12-31", {LOUD: 0.01, QUIET: 0.00001})

    global_signals = compute_funding_signals_backtest(
        df, lookback_readings=3, percentile_long=10, percentile_short=90,
    )
    perpair_signals = compute_funding_signals_backtest(
        df, lookback_readings=3, percentile_long=10, percentile_short=90,
        per_pair=True,
    )
    global_quiet = [s for s in global_signals if s["symbol"] == QUIET]
    perpair_quiet = [s for s in perpair_signals if s["symbol"] == QUIET]
    perpair_loud = [s for s in perpair_signals if s["symbol"] == LOUD]

    # Contra el pool global, los extremos del par quieto no cruzan la vara
    assert len(global_quiet) == 0
    # Contra su propia historia, si genera señales
    assert len(perpair_quiet) > 0
    # Y el par ruidoso sigue generando señales en ambos modos
    assert len(perpair_loud) > 0


def test_symbol_without_train_history_does_not_trade():
    """Anti-leakage: par presente en test pero ausente en train -> 0 señales."""
    train = _make_funding_df("2024-01-01", "2024-06-30", {LOUD: 0.01})
    test = _make_funding_df("2024-07-01", "2024-08-31", {LOUD: 0.01, QUIET: 0.00001})

    thr = fit_funding_thresholds(train, lookback_readings=3,
                                 percentile_long=10, percentile_short=90,
                                 per_pair=True)
    assert QUIET not in thr["by_symbol"]

    signals = classify_signals_in_window(test, thr)
    assert all(s["symbol"] != QUIET for s in signals)
    assert any(s["symbol"] == LOUD for s in signals)


def test_min_pool_guard_skips_short_history():
    """Menos de 90 cumulatives (~1 mes) -> el par se saltea (percentil seria ruido)."""
    df_short = _make_funding_df("2024-01-01", "2024-01-15", {LOUD: 0.01})  # ~42 readings
    thr = fit_funding_thresholds(df_short, lookback_readings=3,
                                 percentile_long=10, percentile_short=90,
                                 per_pair=True)
    assert thr["by_symbol"] == {}
    assert classify_signals_in_window(df_short, thr) == []


@pytest.mark.parametrize("long_only,short_only,banned", [
    (True, False, "SHORT"),
    (False, True, "LONG"),
])
def test_direction_filters_respected_in_per_pair(long_only, short_only, banned):
    df = _make_funding_df("2024-01-01", "2024-12-31", {LOUD: 0.01, QUIET: 0.00001})
    signals = compute_funding_signals_backtest(
        df, lookback_readings=3, percentile_long=10, percentile_short=90,
        long_only=long_only, short_only=short_only, per_pair=True,
    )
    assert len(signals) > 0
    assert all(s["direction"] != banned for s in signals)


def test_per_pair_thresholds_fixed_at_train_do_not_move_with_test():
    """Estructural: la vara se fija en train; cambiar el test no la cambia."""
    train = _make_funding_df("2024-01-01", "2024-06-30", {LOUD: 0.01, QUIET: 0.00001})
    thr = fit_funding_thresholds(train, lookback_readings=3,
                                 percentile_long=10, percentile_short=90,
                                 per_pair=True)
    frozen = {sym: (v["p_long"], v["p_short"]) for sym, v in thr["by_symbol"].items()}

    # Test window con regimen 10x mas violento: la vara NO debe moverse
    test_wild = _make_funding_df("2024-07-01", "2024-09-30", {LOUD: 0.1, QUIET: 0.0001})
    classify_signals_in_window(test_wild, thr)
    assert frozen == {sym: (v["p_long"], v["p_short"]) for sym, v in thr["by_symbol"].items()}
