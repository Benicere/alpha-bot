"""
Per-Pair Ranking with Bull/Bear Market Validation.

After the global sweep finds optimal parameters, this script:
1. Takes the best config from sweep_results
2. Backtests EACH pair individually with that config
3. Splits results into market regimes (bull/bear) using BTC as proxy
4. Ranks pairs by consistency across regimes
5. Only recommends pairs that work in BOTH bull AND bear markets

This is the final anti-overfitting gate: a pair must prove itself in both directions.

Usage:
    .venv/Scripts/python.exe run_pair_ranking.py
    .venv/Scripts/python.exe run_pair_ranking.py --top 5       # Show top 5
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import logging

import numpy as np
import pandas as pd

from src.config import load_config
from src.utils.logging import setup_logging
from src import db
from src.backtest.engine import BacktestConfig, _simulate_trades, preprocess_candles
from src.signals.funding_rate import compute_funding_signals_backtest

log = logging.getLogger("alpha_bot.pair_ranking")

# Minimum requirements for a pair to be considered
MIN_TRADES_TOTAL = 15
MIN_TRADES_PER_REGIME = 5
MIN_PF_BOTH_REGIMES = 1.0   # Must be profitable in both bull AND bear


def classify_market_regimes(candles_df: pd.DataFrame) -> pd.DataFrame:
    """
    Classify each timestamp as BULL or BEAR using BTC 50-day SMA.

    Simple rule: price above 50-period SMA (50 hours ≈ 2 days) = BULL, else BEAR.
    We use a longer 200-period (200 hours ≈ 8 days) for more stable regime detection.
    """
    btc = candles_df[candles_df["symbol"] == "BTC/USDT:USDT"].copy()
    if btc.empty:
        # Fallback: try ETH
        btc = candles_df[candles_df["symbol"] == "ETH/USDT:USDT"].copy()

    if btc.empty:
        raise ValueError("Need BTC or ETH candle data to classify market regimes")

    btc = btc.sort_values("timestamp").reset_index(drop=True)

    # Use 200-hour SMA for regime classification (smooths out noise)
    btc["sma_200"] = btc["close"].rolling(200, min_periods=50).mean()
    btc["regime"] = np.where(btc["close"] >= btc["sma_200"], "BULL", "BEAR")

    # Create a regime lookup: timestamp -> regime
    regime_df = btc[["timestamp", "regime", "close", "sma_200"]].copy()
    regime_df = regime_df.dropna(subset=["sma_200"])

    return regime_df


def get_regime_at_time(regime_df: pd.DataFrame, timestamp) -> str:
    """Get market regime at a specific timestamp."""
    # Ensure timestamp is tz-aware for comparison with regime_df
    ts = pd.Timestamp(timestamp)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    mask = regime_df["timestamp"] <= ts
    if not mask.any():
        return "UNKNOWN"
    return regime_df.loc[mask, "regime"].iloc[-1]


def analyze_pair(
    symbol: str,
    signals: list[dict],
    candles_df: pd.DataFrame,
    regime_df: pd.DataFrame,
    config: BacktestConfig,
) -> dict | None:
    """Analyze a single pair's performance across market regimes."""

    # Filter signals for this pair only
    pair_signals = [s for s in signals if s["symbol"] == symbol]

    if len(pair_signals) < MIN_TRADES_TOTAL:
        return None

    # Run backtest with unlimited positions for single pair analysis
    single_config = BacktestConfig(
        stake_amount=config.stake_amount,
        max_open_positions=10,  # Don't limit for single pair analysis
        stop_loss_pct=config.stop_loss_pct,
        take_profit_pct=config.take_profit_pct,
        max_hold_hours=config.max_hold_hours,
        min_hold_hours=config.min_hold_hours,
        percentile_long=config.percentile_long,
        percentile_short=config.percentile_short,
    )

    trades = _simulate_trades(pair_signals, candles_df, single_config)

    if len(trades) < MIN_TRADES_TOTAL:
        return None

    # Classify each trade into bull/bear regime
    bull_trades = []
    bear_trades = []

    for t in trades:
        regime = get_regime_at_time(regime_df, t["entry_time"])
        if regime == "BULL":
            bull_trades.append(t)
        elif regime == "BEAR":
            bear_trades.append(t)

    # Compute metrics for each regime
    all_metrics = _compute_trade_metrics(trades, "ALL")
    bull_metrics = _compute_trade_metrics(bull_trades, "BULL") if len(bull_trades) >= MIN_TRADES_PER_REGIME else None
    bear_metrics = _compute_trade_metrics(bear_trades, "BEAR") if len(bear_trades) >= MIN_TRADES_PER_REGIME else None

    if bull_metrics is None or bear_metrics is None:
        # Not enough data in both regimes
        return {
            "symbol": symbol,
            "all": all_metrics,
            "bull": bull_metrics,
            "bear": bear_metrics,
            "both_regimes": False,
            "regime_score": 0,
        }

    # Regime consistency score:
    # Both must be profitable (PF > 1.0) and the score rewards balance
    bull_pf = bull_metrics["profit_factor"]
    bear_pf = bear_metrics["profit_factor"]

    both_profitable = bull_pf > MIN_PF_BOTH_REGIMES and bear_pf > MIN_PF_BOTH_REGIMES

    # Score: harmonic mean of bull/bear PF (penalizes imbalance)
    # Then multiply by consistency (% of ALL trades profitable)
    if both_profitable:
        harmonic_pf = 2 * bull_pf * bear_pf / (bull_pf + bear_pf)
        consistency = all_metrics["win_rate"] / 100
        regime_score = harmonic_pf * consistency
    else:
        regime_score = 0

    return {
        "symbol": symbol,
        "all": all_metrics,
        "bull": bull_metrics,
        "bear": bear_metrics,
        "both_regimes": both_profitable,
        "regime_score": round(regime_score, 3),
    }


def _compute_trade_metrics(trades: list[dict], label: str) -> dict | None:
    """Compute standard metrics for a set of trades."""
    if not trades:
        return None

    net_pnl = [t["pnl_usd"] - t["fees_usd"] for t in trades]

    gross_profit = sum(p for p in net_pnl if p > 0)
    gross_loss = abs(sum(p for p in net_pnl if p <= 0))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0
    wins = sum(1 for p in net_pnl if p > 0)
    total = len(net_pnl)

    # Drawdown
    equity = np.cumsum(net_pnl) + 1000
    peak = np.maximum.accumulate(equity)
    dd = (peak - equity) / peak * 100
    max_dd = np.max(dd) if len(dd) > 0 else 0

    return {
        "label": label,
        "trades": total,
        "wins": wins,
        "win_rate": round(wins / total * 100, 1),
        "profit_factor": round(profit_factor, 2),
        "total_pnl": round(sum(net_pnl), 2),
        "avg_pnl": round(np.mean(net_pnl), 2),
        "max_drawdown": round(max_dd, 1),
    }


async def main():
    parser = argparse.ArgumentParser(description="Per-Pair Ranking with Bull/Bear Validation")
    parser.add_argument("--top", type=int, default=10, help="Show top N pairs (default: 10)")
    args = parser.parse_args()

    cfg = load_config()
    setup_logging("INFO")
    await db.init_pool(cfg)

    try:
        # Get best config — SOLO de la ultima corrida (la tabla es acumulativa
        # y sweeps viejos con look-ahead bias tienen scores inflados).
        best_row = await db.fetch_one(
            "SELECT * FROM sweep_results "
            "WHERE run_time = (SELECT MAX(run_time) FROM sweep_results) "
            "ORDER BY score DESC LIMIT 1"
        )

        if best_row is None:
            print("No sweep results found. Run run_sweep.py first.")
            return

        long_only = cfg["signals"]["funding_rate"].get("long_only", False)
        config = BacktestConfig(
            stake_amount=200.0,
            max_open_positions=2,
            stop_loss_pct=best_row["stop_loss_pct"],
            take_profit_pct=best_row["take_profit_pct"],
            max_hold_hours=best_row["max_hold_hours"],
            min_hold_hours=best_row["min_hold_hours"],
            lookback_readings=best_row.get("lookback_readings") or 3,
            percentile_long=best_row["percentile_long"],
            percentile_short=best_row["percentile_short"],
        )

        print(f"Using best sweep config: P{config.percentile_long:.0f}/P{config.percentile_short:.0f} "
              f"lb{config.lookback_readings} SL={config.stop_loss_pct}% TP={config.take_profit_pct}% "
              f"Hold={config.min_hold_hours}-{config.max_hold_hours}h long_only={long_only}")
        print()

        # Load data
        print("Loading data...")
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

        print(f"  Funding: {len(funding_df):,} rows, {funding_df['symbol'].nunique()} symbols")
        print(f"  Candles: {len(candles_df):,} rows")
        print(f"  Range:   {funding_df['timestamp'].min()} to {funding_df['timestamp'].max()}")

        # Classify market regimes
        print("\nClassifying market regimes (BTC SMA-200)...")
        regime_df = classify_market_regimes(candles_df)

        bull_pct = (regime_df["regime"] == "BULL").mean() * 100
        bear_pct = (regime_df["regime"] == "BEAR").mean() * 100
        print(f"  Bull: {bull_pct:.1f}% | Bear: {bear_pct:.1f}%")

        # Generate signals with best config
        print("\nGenerating signals...")
        signals = compute_funding_signals_backtest(
            funding_df,
            lookback_readings=config.lookback_readings,
            percentile_long=config.percentile_long,
            percentile_short=config.percentile_short,
            long_only=long_only,
        )
        print(f"  Total signals: {len(signals)}")

        # Get unique symbols
        symbols = sorted(set(s["symbol"] for s in signals))
        print(f"  Symbols with signals: {len(symbols)}")

        # Pre-process candles to numpy arrays (once)
        print("Pre-processing candles...", flush=True)
        candle_arrays = preprocess_candles(candles_df)

        # Analyze each pair
        print(f"\nAnalyzing {len(symbols)} pairs across market regimes...", flush=True)
        results = []
        for i, sym in enumerate(symbols, 1):
            result = analyze_pair(sym, signals, candle_arrays, regime_df, config)
            if result is not None:
                results.append(result)
            if i % 5 == 0 or i == len(symbols):
                print(f"  {i}/{len(symbols)} pairs analyzed", flush=True)

        # Separate: pairs that work in both regimes vs others
        both_regime = [r for r in results if r["both_regimes"]]
        single_regime = [r for r in results if not r["both_regimes"] and r["all"] is not None]

        # Sort by regime score
        both_regime.sort(key=lambda r: r["regime_score"], reverse=True)
        single_regime.sort(key=lambda r: r["all"]["profit_factor"] if r["all"] else 0, reverse=True)

        # Print results
        print()
        print("=" * 120)
        print("PAIRS THAT WORK IN BOTH BULL AND BEAR MARKETS")
        print("=" * 120)
        print(f"{'#':>3} {'Symbol':<18} {'Score':>6} | {'ALL':>6} {'Trades':>6} {'WR%':>5} {'PnL$':>8} {'DD%':>5} | "
              f"{'BULL_PF':>7} {'B_Trd':>5} {'B_WR%':>5} | {'BEAR_PF':>7} {'B_Trd':>5} {'B_WR%':>5}")
        print("-" * 120)

        for i, r in enumerate(both_regime[:args.top]):
            a = r["all"]
            b = r["bull"]
            br = r["bear"]
            print(f"{i+1:>3} {r['symbol']:<18} {r['regime_score']:>6.2f} | "
                  f"{a['profit_factor']:>6.2f} {a['trades']:>6} {a['win_rate']:>5.1f} {a['total_pnl']:>8.1f} {a['max_drawdown']:>5.1f} | "
                  f"{b['profit_factor']:>7.2f} {b['trades']:>5} {b['win_rate']:>5.1f} | "
                  f"{br['profit_factor']:>7.2f} {br['trades']:>5} {br['win_rate']:>5.1f}")

        if not both_regime:
            print("  (No pairs passed the both-regimes filter)")

        # Also show pairs that only work in one regime (for awareness)
        if single_regime:
            print(f"\n{'=' * 80}")
            print("PAIRS WITH DATA IN ONLY ONE REGIME (less reliable)")
            print("=" * 80)
            for r in single_regime[:5]:
                a = r["all"]
                regime_info = ""
                if r["bull"]:
                    regime_info = f"Bull only: PF={r['bull']['profit_factor']:.2f}"
                if r["bear"]:
                    regime_info = f"Bear only: PF={r['bear']['profit_factor']:.2f}"
                print(f"  {r['symbol']:<18} ALL: PF={a['profit_factor']:.2f} Trades={a['trades']} WR={a['win_rate']:.1f}% | {regime_info}")

        # Final recommendation
        print(f"\n{'=' * 80}")
        print("RECOMMENDATION FOR PAPER TRADING (max_open_positions=2)")
        print("=" * 80)

        recommended = both_regime[:min(args.top, len(both_regime))]
        if recommended:
            rec_symbols = [r["symbol"] for r in recommended]
            print(f"\nTop {len(recommended)} pairs (profitable in BOTH bull and bear):")
            for i, r in enumerate(recommended):
                a = r["all"]
                print(f"  {i+1}. {r['symbol']:<18} PF={a['profit_factor']:.2f}  "
                      f"Bull_PF={r['bull']['profit_factor']:.2f}  "
                      f"Bear_PF={r['bear']['profit_factor']:.2f}  "
                      f"Score={r['regime_score']:.2f}")

            print("\nWhitelist for config.yaml:")
            for sym in rec_symbols:
                r = next(x for x in recommended if x["symbol"] == sym)
                print(f'    - "{sym}"    # Score={r["regime_score"]:.2f} '
                      f'Bull_PF={r["bull"]["profit_factor"]:.2f} '
                      f'Bear_PF={r["bear"]["profit_factor"]:.2f}')
        else:
            print("  No pairs passed all filters. Consider relaxing criteria or adding more data.")

        # Save to CSV
        rows = []
        for r in results:
            if r["all"] is None:
                continue
            row = {
                "symbol": r["symbol"],
                "regime_score": r["regime_score"],
                "both_regimes": r["both_regimes"],
                "all_pf": r["all"]["profit_factor"],
                "all_trades": r["all"]["trades"],
                "all_win_rate": r["all"]["win_rate"],
                "all_total_pnl": r["all"]["total_pnl"],
                "all_max_dd": r["all"]["max_drawdown"],
            }
            if r["bull"]:
                row.update({
                    "bull_pf": r["bull"]["profit_factor"],
                    "bull_trades": r["bull"]["trades"],
                    "bull_win_rate": r["bull"]["win_rate"],
                })
            if r["bear"]:
                row.update({
                    "bear_pf": r["bear"]["profit_factor"],
                    "bear_trades": r["bear"]["trades"],
                    "bear_win_rate": r["bear"]["win_rate"],
                })
            rows.append(row)

        pd.DataFrame(rows).to_csv("reports/pair_ranking.csv", index=False)
        print(f"\nFull ranking saved to reports/pair_ranking.csv ({len(rows)} pairs)")

    finally:
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
