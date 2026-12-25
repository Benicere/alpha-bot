"""
Open Interest Divergence Signal.

Logic:
- When OI increases significantly but price moves against it → divergence.
- OI up + price down = longs accumulating against the trend → squeeze SHORT likely
- OI up + price up excessively = could be overextended → potential reversal
- OI spike + price flat = positions building in a range → breakout imminent

The direction of the divergence tells us which side is overleveraged.
"""

import logging

import pandas as pd

log = logging.getLogger("alpha_bot.signals.open_interest")


def compute_oi_signals_backtest(
    oi_df: pd.DataFrame,
    candles_df: pd.DataFrame,
    lookback_hours: int = 6,
    divergence_threshold: float = 0.03,
    oi_change_threshold: float = 0.02,
) -> list[dict]:
    """
    Generate OI divergence signals from historical data.

    A divergence occurs when:
    - OI changes by > oi_change_threshold (2%) in lookback window
    - Price moves in opposite direction by > divergence_threshold (3%)
    - OR price barely moves while OI spikes (squeeze setup)

    Args:
        oi_df: DataFrame with [symbol, timestamp, oi_notional, price]
        candles_df: DataFrame with [symbol, timestamp, close]
        lookback_hours: window to measure OI change
        divergence_threshold: min price change to count as divergence
        oi_change_threshold: min OI change to trigger analysis

    Returns:
        List of signal dicts
    """
    signals: list[dict] = []

    if oi_df.empty:
        return signals

    for symbol, oi_group in oi_df.groupby("symbol"):
        oi_group = oi_group.sort_values("timestamp").reset_index(drop=True)

        if len(oi_group) < 2:
            continue

        # Get matching candles
        sym_candles = candles_df[candles_df["symbol"] == symbol].sort_values("timestamp")
        if sym_candles.empty:
            continue

        # Sample OI at hourly intervals to reduce noise
        oi_group = oi_group.set_index("timestamp").resample("1h").last().dropna(subset=["oi_notional"]).reset_index()

        for i in range(lookback_hours, len(oi_group)):
            current = oi_group.iloc[i]
            past = oi_group.iloc[i - lookback_hours]

            # OI change
            if past["oi_notional"] == 0:
                continue
            oi_change_pct = (current["oi_notional"] - past["oi_notional"]) / past["oi_notional"]

            # Only trigger if OI changed significantly
            if abs(oi_change_pct) < oi_change_threshold:
                continue

            # Price change in same window
            current_ts = current["timestamp"]
            past_ts = past["timestamp"]

            past_candles = sym_candles[sym_candles["timestamp"] <= past_ts]
            current_candles = sym_candles[sym_candles["timestamp"] <= current_ts]

            if past_candles.empty or current_candles.empty:
                continue

            price_start = past_candles.iloc[-1]["close"]
            price_end = current_candles.iloc[-1]["close"]

            if price_start == 0:
                continue

            price_change_pct = (price_end - price_start) / price_start

            # Detect divergence patterns
            signal = _classify_divergence(
                symbol, current_ts, oi_change_pct, price_change_pct,
                divergence_threshold,
            )

            if signal:
                signals.append(signal)

    log.info("OI divergence signals: %d generated", len(signals))
    return signals


def _classify_divergence(
    symbol: str,
    timestamp,
    oi_change: float,
    price_change: float,
    threshold: float,
) -> dict | None:
    """Classify OI/price divergence into a trading signal."""

    # OI up + price down significantly → shorts getting squeezed, more longs entering
    # This often precedes a continuation down (longs get liquidated)
    if oi_change > 0.02 and price_change < -threshold:
        return {
            "symbol": symbol,
            "timestamp": pd.Timestamp(timestamp),
            "direction": "SHORT",
            "strength": min(1.0, abs(price_change) / threshold),
            "signal_subtype": "oi_up_price_down",
            "oi_change_pct": round(oi_change * 100, 2),
            "price_change_pct": round(price_change * 100, 2),
        }

    # OI up + price up significantly → longs piling in
    # When OI is very high + price extended, reversal likely
    if oi_change > 0.03 and price_change > threshold:
        return {
            "symbol": symbol,
            "timestamp": pd.Timestamp(timestamp),
            "direction": "SHORT",  # Contrarian: too many longs
            "strength": min(1.0, oi_change / 0.05),
            "signal_subtype": "oi_up_price_up_extended",
            "oi_change_pct": round(oi_change * 100, 2),
            "price_change_pct": round(price_change * 100, 2),
        }

    # OI down + price up → shorts closing (covering), less conviction
    # Not a strong signal on its own
    if oi_change < -0.02 and price_change > threshold:
        return {
            "symbol": symbol,
            "timestamp": pd.Timestamp(timestamp),
            "direction": "SHORT",  # Rally on short covering = weak, fade it
            "strength": min(1.0, abs(oi_change) / 0.05) * 0.5,  # Lower strength
            "signal_subtype": "oi_down_price_up_covering",
            "oi_change_pct": round(oi_change * 100, 2),
            "price_change_pct": round(price_change * 100, 2),
        }

    return None
