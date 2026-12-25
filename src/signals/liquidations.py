"""
Liquidation Cascade Signal.

Logic:
- Large liquidation clusters indicate forced selling/buying.
- When many longs get liquidated → price dumps → more longs liquidated → cascade.
- The cascade creates momentum. Once detected, trade in the cascade direction.
- Risk: entering too late when cascade is almost over → use time decay.

Detection:
- Sum liquidation notional in a rolling window (e.g., 5 minutes).
- If total exceeds threshold → cascade detected.
- Direction: if SELL liquidations dominate → longs being liquidated → SHORT momentum.
            if BUY liquidations dominate → shorts being liquidated → LONG momentum.
"""

import logging

import pandas as pd

log = logging.getLogger("alpha_bot.signals.liquidations")


def compute_liquidation_signals_backtest(
    liquidations_df: pd.DataFrame,
    cascade_threshold_usd: float = 500_000,
    cascade_window_minutes: int = 5,
    cooldown_minutes: int = 30,
) -> list[dict]:
    """
    Detect liquidation cascades from historical data.

    Args:
        liquidations_df: DataFrame with [symbol, timestamp, side, notional_usd]
        cascade_threshold_usd: min USD liquidated in window to trigger signal
        cascade_window_minutes: rolling window for cascade detection
        cooldown_minutes: min time between signals for same symbol

    Returns:
        List of signal dicts
    """
    signals: list[dict] = []

    if liquidations_df.empty:
        return signals

    for symbol, group in liquidations_df.groupby("symbol"):
        group = group.sort_values("timestamp").reset_index(drop=True)

        if group.empty:
            continue

        # Rolling window aggregation
        group = group.set_index("timestamp")
        window = f"{cascade_window_minutes}min"

        # Sum notional by side in rolling windows
        sell_liqs = group[group["side"] == "SELL"]["notional_usd"].rolling(window).sum()
        buy_liqs = group[group["side"] == "BUY"]["notional_usd"].rolling(window).sum()

        # Combine
        group["sell_cascade"] = sell_liqs.reindex(group.index).fillna(0)
        group["buy_cascade"] = buy_liqs.reindex(group.index).fillna(0)

        group = group.reset_index()

        last_signal_time = None

        for _, row in group.iterrows():
            ts = row["timestamp"]

            # Cooldown check
            if last_signal_time is not None:
                elapsed = (ts - last_signal_time).total_seconds() / 60
                if elapsed < cooldown_minutes:
                    continue

            # SELL liquidations = longs being closed = downward pressure → SHORT
            if row["sell_cascade"] >= cascade_threshold_usd:
                strength = min(1.0, row["sell_cascade"] / (cascade_threshold_usd * 3))
                signals.append({
                    "symbol": symbol,
                    "timestamp": pd.Timestamp(ts),
                    "direction": "SHORT",
                    "strength": strength,
                    "signal_subtype": "long_liquidation_cascade",
                    "cascade_usd": round(row["sell_cascade"], 0),
                })
                last_signal_time = ts

            # BUY liquidations = shorts being closed = upward pressure → LONG
            elif row["buy_cascade"] >= cascade_threshold_usd:
                strength = min(1.0, row["buy_cascade"] / (cascade_threshold_usd * 3))
                signals.append({
                    "symbol": symbol,
                    "timestamp": pd.Timestamp(ts),
                    "direction": "LONG",
                    "strength": strength,
                    "signal_subtype": "short_liquidation_cascade",
                    "cascade_usd": round(row["buy_cascade"], 0),
                })
                last_signal_time = ts

    log.info("Liquidation cascade signals: %d generated", len(signals))
    return signals
