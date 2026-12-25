"""
Train ML Signal Scorer from paper trading results.

Uses closed paper trades as training data.
Run periodically (e.g., weekly) to improve the model.

Usage: .venv/Scripts/python.exe run_train_ml.py
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import asyncio
import pandas as pd

from src.config import load_config
from src.utils.logging import setup_logging
from src import db
from src.ml.trainer import train_walk_forward


async def main():
    cfg = load_config()
    setup_logging("INFO")
    await db.init_pool(cfg)

    try:
        print("Loading data for ML training...")

        # Load closed paper trades
        trades_rows = await db.fetch_all("""
            SELECT symbol, side, entry_time, exit_time, entry_price, exit_price,
                   pnl_usd, fees_usd,
                   COALESCE((metadata->>'cumulative_funding')::float, 0) as cumulative_funding
            FROM trades
            WHERE exit_time IS NOT NULL AND is_paper = TRUE
            ORDER BY entry_time
        """)
        trades_df = pd.DataFrame(trades_rows)

        if trades_df.empty:
            print("No closed paper trades found. Run the bot first to generate trades.")
            return

        print(f"  Trades: {len(trades_df)}")

        # Load market data
        funding_rows = await db.fetch_all(
            "SELECT symbol, timestamp, rate FROM funding_rates ORDER BY symbol, timestamp"
        )
        funding_df = pd.DataFrame(funding_rows)
        funding_df["timestamp"] = pd.to_datetime(funding_df["timestamp"], utc=True)

        candle_rows = await db.fetch_all(
            "SELECT symbol, timestamp, open, high, low, close, volume "
            "FROM candles WHERE timeframe = '1h' ORDER BY symbol, timestamp"
        )
        candles_df = pd.DataFrame(candle_rows)
        candles_df["timestamp"] = pd.to_datetime(candles_df["timestamp"], utc=True)

        oi_rows = await db.fetch_all(
            "SELECT symbol, timestamp, oi_notional FROM open_interest ORDER BY symbol, timestamp"
        )
        oi_df = pd.DataFrame(oi_rows)
        if not oi_df.empty:
            oi_df["timestamp"] = pd.to_datetime(oi_df["timestamp"], utc=True)

        print(f"  Funding: {len(funding_df)} rows")
        print(f"  Candles: {len(candles_df)} rows")
        print(f"  OI: {len(oi_df)} rows")

        # Train
        print("\nTraining walk-forward model...")
        result = train_walk_forward(
            trades_df, funding_df, candles_df,
            oi_df=oi_df if not oi_df.empty else None,
        )

        if result["model"] is None:
            print(f"\nTraining failed: {result.get('message', 'unknown reason')}")
            return

        # Report
        print(f"\n{'=' * 50}")
        print("  ML TRAINING RESULTS")
        print(f"{'=' * 50}")
        print(f"  Total samples:    {result['total_samples']}")
        print(f"  Positive rate:    {result['positive_rate']}%")
        print(f"  Walk-forward folds: {len(result['folds'])}")

        if result["folds"]:
            print("\n  Per-fold results:")
            for f in result["folds"]:
                print(f"    Fold {f['fold']}: acc={f['accuracy']} prec={f['precision']} "
                      f"rec={f['recall']} f1={f['f1']} (train={f['train_size']} test={f['test_size']})")

        if result.get("feature_importance"):
            print("\n  Top features:")
            for fname, imp in result["feature_importance"]:
                print(f"    {fname:25s} importance={imp}")

        print("\nModel saved to models/signal_scorer.pkl")
        print("Enable ML in config.yaml: set ml.enabled to true")

    finally:
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
