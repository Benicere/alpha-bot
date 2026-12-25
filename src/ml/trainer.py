"""
ML Trainer with Walk-Forward Validation.

Trains LightGBM to score signal reliability.
Walk-forward: train on 60 days, test on 30 days, rolling.
"""

import logging
import pickle
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score

from src.ml.features import build_features_for_signal

log = logging.getLogger("alpha_bot.ml.trainer")

MODELS_DIR = Path(__file__).parent.parent.parent / "models"


def train_walk_forward(
    trades_df: pd.DataFrame,
    funding_df: pd.DataFrame,
    candles_df: pd.DataFrame,
    oi_df: pd.DataFrame | None = None,
    train_days: int = 60,
    test_days: int = 30,
) -> dict:
    """
    Walk-forward training of LightGBM signal scorer.

    Returns dict with model, metrics per fold, and overall performance.
    """
    MODELS_DIR.mkdir(parents=True, exist_ok=True)

    # Build signals with outcomes from trades
    signals_with_outcomes = _trades_to_labeled_signals(trades_df)
    log.info("Labeled signals: %d total (%d profitable)",
             len(signals_with_outcomes),
             sum(1 for s in signals_with_outcomes if s["profitable"]))

    if len(signals_with_outcomes) < 50:
        log.warning("Insufficient labeled signals (%d). Need 50+.", len(signals_with_outcomes))
        return {"model": None, "folds": [], "message": "Insufficient data"}

    # Build features for all signals
    all_features = []
    all_targets = []
    all_times = []

    for sig in signals_with_outcomes:
        feats = build_features_for_signal(sig, funding_df, candles_df, oi_df)
        if feats is None:
            continue
        all_features.append(feats)
        all_targets.append(1 if sig["profitable"] else 0)
        all_times.append(sig["timestamp"])

    if not all_features:
        return {"model": None, "folds": [], "message": "Could not build features"}

    X = pd.DataFrame(all_features)
    y = np.array(all_targets)
    times = pd.DatetimeIndex(all_times)

    log.info("Feature matrix: %d samples, %d features", len(X), len(X.columns))

    # Walk-forward splits
    folds = _create_walk_forward_splits(times, train_days, test_days)
    log.info("Walk-forward: %d folds", len(folds))

    fold_results = []
    best_model = None
    best_f1 = 0

    for i, (train_idx, test_idx) in enumerate(folds):
        X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
        y_train, y_test = y[train_idx], y[test_idx]

        if len(X_train) < 20 or len(X_test) < 5:
            continue

        model = lgb.LGBMClassifier(
            n_estimators=100,
            learning_rate=0.05,
            max_depth=5,
            num_leaves=31,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_samples=10,
            random_state=42,
            verbose=-1,
        )

        model.fit(X_train, y_train)
        y_pred = model.predict(X_test)
        y_proba = model.predict_proba(X_test)[:, 1]

        acc = accuracy_score(y_test, y_pred)
        prec = precision_score(y_test, y_pred, zero_division=0)
        rec = recall_score(y_test, y_pred, zero_division=0)
        f1 = f1_score(y_test, y_pred, zero_division=0)

        fold_results.append({
            "fold": i + 1,
            "train_size": len(X_train),
            "test_size": len(X_test),
            "accuracy": round(acc, 3),
            "precision": round(prec, 3),
            "recall": round(rec, 3),
            "f1": round(f1, 3),
        })

        log.info("Fold %d: acc=%.3f prec=%.3f rec=%.3f f1=%.3f (train=%d test=%d)",
                 i + 1, acc, prec, rec, f1, len(X_train), len(X_test))

        if f1 > best_f1:
            best_f1 = f1
            best_model = model

    # Train final model on all data
    final_model = lgb.LGBMClassifier(
        n_estimators=100,
        learning_rate=0.05,
        max_depth=5,
        num_leaves=31,
        subsample=0.8,
        colsample_bytree=0.8,
        min_child_samples=10,
        random_state=42,
        verbose=-1,
    )
    final_model.fit(X, y)

    # Save model
    model_path = MODELS_DIR / "signal_scorer.pkl"
    with open(model_path, "wb") as f:
        pickle.dump({"model": final_model, "feature_names": list(X.columns)}, f)
    log.info("Model saved to %s", model_path)

    # Feature importance
    importances = dict(zip(X.columns, final_model.feature_importances_))
    sorted_imp = sorted(importances.items(), key=lambda x: x[1], reverse=True)

    return {
        "model": final_model,
        "feature_names": list(X.columns),
        "folds": fold_results,
        "feature_importance": sorted_imp[:10],
        "total_samples": len(X),
        "positive_rate": round(y.mean() * 100, 1),
    }


def _trades_to_labeled_signals(trades_df: pd.DataFrame) -> list[dict]:
    """Convert trade results into labeled signals for ML training."""
    signals = []
    for _, trade in trades_df.iterrows():
        # pnl_usd en la tabla trades del bot vivo YA es neto de fees (el
        # executor guarda stake*pnl_pct - fees). Restar fees de nuevo
        # etiquetaba como perdedores a ganadores chicos (label noise).
        net_pnl = trade["pnl_usd"]
        signals.append({
            "symbol": trade["symbol"],
            "timestamp": trade["entry_time"],
            "direction": trade["side"],
            "strength": 0.5,
            "cumulative_funding": trade.get("cumulative_funding", 0),
            "profitable": net_pnl > 0,
        })
    return signals


def _create_walk_forward_splits(
    times: pd.DatetimeIndex,
    train_days: int,
    test_days: int,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Create walk-forward time-based splits."""
    folds = []
    min_time = times.min()
    max_time = times.max()

    train_delta = pd.Timedelta(days=train_days)
    test_delta = pd.Timedelta(days=test_days)

    current_start = min_time

    while current_start + train_delta + test_delta <= max_time:
        train_end = current_start + train_delta
        test_end = train_end + test_delta

        train_mask = (times >= current_start) & (times < train_end)
        test_mask = (times >= train_end) & (times < test_end)

        train_idx = np.where(train_mask)[0]
        test_idx = np.where(test_mask)[0]

        if len(train_idx) > 0 and len(test_idx) > 0:
            folds.append((train_idx, test_idx))

        current_start += test_delta  # Slide forward

    return folds
