"""
ML Feature Engineering.

The ML model does NOT predict price. It predicts:
"Given a funding rate signal, how reliable is it right now?"

Features capture CONTEXT around the signal, not the signal itself.
"""

import numpy as np
import pandas as pd


def build_features_for_signal(
    signal: dict,
    funding_df: pd.DataFrame,
    candles_df: pd.DataFrame,
    oi_df: pd.DataFrame | None = None,
) -> dict | None:
    """
    Build feature vector for a single signal.

    Returns dict of features, or None if insufficient data.
    """
    symbol = signal["symbol"]
    ts = signal["timestamp"]

    # Get candles for this symbol up to signal time
    sym_candles = candles_df[
        (candles_df["symbol"] == symbol) & (candles_df["timestamp"] <= ts)
    ].sort_values("timestamp")

    if len(sym_candles) < 24:  # Need at least 24 candles (24h)
        return None

    recent = sym_candles.tail(24)
    close = recent["close"].values
    high = recent["high"].values
    low = recent["low"].values
    volume = recent["volume"].values

    # Get funding history for this symbol
    sym_funding = funding_df[
        (funding_df["symbol"] == symbol) & (funding_df["timestamp"] <= ts)
    ].sort_values("timestamp")

    features = {}

    # === Price context features ===
    features["price_return_1h"] = (close[-1] - close[-2]) / close[-2] if close[-2] != 0 else 0
    features["price_return_4h"] = (close[-1] - close[-5]) / close[-5] if len(close) >= 5 and close[-5] != 0 else 0
    features["price_return_12h"] = (close[-1] - close[-13]) / close[-13] if len(close) >= 13 and close[-13] != 0 else 0
    features["price_return_24h"] = (close[-1] - close[0]) / close[0] if close[0] != 0 else 0

    # === Volatility features ===
    returns = np.diff(close) / close[:-1]
    features["volatility_24h"] = np.std(returns) if len(returns) > 1 else 0
    features["atr_pct"] = np.mean(high - low) / close[-1] if close[-1] != 0 else 0

    # High-low range last 24h
    features["range_24h_pct"] = (max(high) - min(low)) / close[-1] if close[-1] != 0 else 0

    # === Volume features ===
    avg_vol = np.mean(volume[:-1]) if len(volume) > 1 else 1
    features["volume_ratio"] = volume[-1] / avg_vol if avg_vol > 0 else 1
    features["volume_trend"] = (
        np.mean(volume[-4:]) / np.mean(volume[-12:-4])
        if len(volume) >= 12 and np.mean(volume[-12:-4]) > 0
        else 1
    )

    # === Trend features ===
    # Simple: price vs moving averages
    ema_12 = pd.Series(close).ewm(span=12).mean().iloc[-1]
    ema_24 = pd.Series(close).ewm(span=24).mean().iloc[-1]
    features["price_vs_ema12"] = (close[-1] - ema_12) / ema_12 if ema_12 != 0 else 0
    features["price_vs_ema24"] = (close[-1] - ema_24) / ema_24 if ema_24 != 0 else 0
    features["ema_cross"] = 1.0 if ema_12 > ema_24 else -1.0

    # === Funding context features ===
    if len(sym_funding) >= 3:
        recent_rates = sym_funding["rate"].tail(9).values  # Last 3 days
        features["funding_mean_3d"] = np.mean(recent_rates)
        features["funding_std_3d"] = np.std(recent_rates)
        features["funding_trend"] = recent_rates[-1] - recent_rates[0] if len(recent_rates) > 1 else 0
    else:
        features["funding_mean_3d"] = 0
        features["funding_std_3d"] = 0
        features["funding_trend"] = 0

    # === Time features ===
    # El guard chequeaba `hour` pero después usaba `dayofweek`, que existe en
    # pandas.Timestamp y NO en datetime.datetime. Un datetime —que es lo que
    # devuelve la DB— pasaba el guard y reventaba con AttributeError en la línea
    # siguiente. Estuvo latente porque el ML nunca se activó; se arregló el
    # 09/09/2026 al escribirle tests.
    if hasattr(ts, "hour"):
        features["hour_of_day"] = ts.hour
        # pandas expone `dayofweek`; la librería estándar, `weekday()`. Ambas
        # cuentan igual (lunes = 0), así que el valor es el mismo.
        features["day_of_week"] = (ts.dayofweek if hasattr(ts, "dayofweek")
                                   else ts.weekday())
    else:
        features["hour_of_day"] = 12
        features["day_of_week"] = 3

    # === Signal features ===
    features["signal_strength"] = signal.get("strength", 0.5)
    features["signal_direction_long"] = 1.0 if signal.get("direction") == "LONG" else 0.0
    features["cumulative_funding"] = signal.get("cumulative_funding", 0)

    # === OI features (if available) ===
    if oi_df is not None and not oi_df.empty:
        sym_oi = oi_df[
            (oi_df["symbol"] == symbol) & (oi_df["timestamp"] <= ts)
        ].sort_values("timestamp")
        if len(sym_oi) >= 2:
            oi_vals = sym_oi["oi_notional"].tail(12).values
            features["oi_change_pct"] = (oi_vals[-1] - oi_vals[0]) / oi_vals[0] if oi_vals[0] != 0 else 0
        else:
            features["oi_change_pct"] = 0
    else:
        features["oi_change_pct"] = 0

    return features


def build_training_dataset(
    signals_with_outcomes: list[dict],
    funding_df: pd.DataFrame,
    candles_df: pd.DataFrame,
    oi_df: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.Series]:
    """
    Build feature matrix X and target vector y for ML training.

    signals_with_outcomes: list of dicts with signal info + 'profitable' boolean
    Returns (X, y) where y = 1 if trade was profitable, 0 if not.
    """
    rows = []
    targets = []

    for sig in signals_with_outcomes:
        feats = build_features_for_signal(sig, funding_df, candles_df, oi_df)
        if feats is None:
            continue
        rows.append(feats)
        targets.append(1 if sig.get("profitable", False) else 0)

    if not rows:
        return pd.DataFrame(), pd.Series(dtype=float)

    X = pd.DataFrame(rows)
    y = pd.Series(targets, name="profitable")

    return X, y
