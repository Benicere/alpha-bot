"""
Quick comparison of percentile_long thresholds (3, 5, 8) for the whitelist pairs.

Tests how results differ when we trigger long signals at different funding extremes.
Uses the same other params as the sweep best (SL=1.5%, TP=8.0%, hold=8-24h).

Usage:
    .venv/Scripts/python.exe run_percentile_compare.py
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import asyncio
import pandas as pd
from src.config import load_config
from src import db
from src import pairs as pair_registry
from src.backtest.engine import BacktestConfig, _simulate_trades, preprocess_candles
from src.signals.funding_rate import compute_funding_signals_backtest

# La whitelist se lee de config/pairs.yaml via src.pairs (Mandamiento 1).
# Hasta el 10/06/2026 este script tenia hardcodeada la whitelist VIEJA
# (BULLA/4/RUNE/SUSHI/DYDX/MANA — pares descartados el 15/04/2026).
WHITELIST = pair_registry.whitelist()

PERCENTILE_TESTS = [
    (3, 97),   # Very extreme — fewer signals, higher edge per trade expected
    (5, 95),   # Tight
    (8, 85),   # Current best from sweep
]


async def main():
    cfg = load_config()
    await db.init_pool(cfg)

    print("Loading data...")
    funding_rows = await db.fetch_all(
        "SELECT symbol, timestamp, rate FROM funding_rates "
        "WHERE symbol = ANY(%s) ORDER BY symbol, timestamp",
        (WHITELIST,),
    )
    funding_df = pd.DataFrame(funding_rows)
    if funding_df.empty:
        print("No funding data found for whitelist pairs.")
        return
    funding_df["timestamp"] = pd.to_datetime(funding_df["timestamp"], utc=True)

    candle_rows = await db.fetch_all(
        "SELECT symbol, timestamp, open, high, low, close, volume "
        "FROM candles WHERE timeframe = '1h' AND symbol = ANY(%s) ORDER BY symbol, timestamp",
        (WHITELIST,),
    )
    candles_df = pd.DataFrame(candle_rows)
    candles_df["timestamp"] = pd.to_datetime(candles_df["timestamp"], utc=True)

    print(f"  Funding rows: {len(funding_df):,} | Candle rows: {len(candles_df):,}")
    candle_arrays = preprocess_candles(candles_df)

    print()
    print(f"{'Threshold':<15} {'Symbol':<20} {'PF':>6} {'Trades':>7} {'WR%':>6} {'PnL$':>8} {'DD%':>6}")
    print("-" * 75)

    for p_long, p_short in PERCENTILE_TESTS:
        config = BacktestConfig(
            stake_amount=200.0,
            max_open_positions=2,
            stop_loss_pct=1.5,
            take_profit_pct=8.0,
            max_hold_hours=24.0,
            min_hold_hours=8.0,
            percentile_long=float(p_long),
            percentile_short=float(p_short),
        )
        signals = compute_funding_signals_backtest(
            funding_df,
            lookback_readings=3,
            percentile_long=float(p_long),
            percentile_short=float(p_short),
        )

        label = f"P{p_long}/P{p_short}"
        totals = {"pnl": 0, "trades": 0, "wins": 0}

        for sym in WHITELIST:
            sym_signals = [s for s in signals if s["symbol"] == sym]
            if len(sym_signals) < 5:
                print(f"{label:<15} {sym:<20} {'N/A':>6} {len(sym_signals):>7} {'--':>6} {'--':>8} {'--':>6}")
                continue

            if sym not in candle_arrays:
                continue

            trades = _simulate_trades(sym_signals, candle_arrays, config)
            if not trades:
                continue

            pnl = sum(t["pnl_usd"] for t in trades)
            wins = sum(1 for t in trades if t["pnl_usd"] > 0)
            win_rate = wins / len(trades) * 100

            gross_profit = sum(t["pnl_usd"] for t in trades if t["pnl_usd"] > 0)
            gross_loss = abs(sum(t["pnl_usd"] for t in trades if t["pnl_usd"] < 0))
            pf = gross_profit / gross_loss if gross_loss > 0 else 999.0

            # Max drawdown
            equity = 1000.0
            peak = equity
            max_dd = 0.0
            for t in trades:
                equity += t["pnl_usd"]
                if equity > peak:
                    peak = equity
                dd = (peak - equity) / peak * 100
                if dd > max_dd:
                    max_dd = dd

            totals["pnl"] += pnl
            totals["trades"] += len(trades)
            totals["wins"] += wins

            print(f"{label:<15} {sym:<20} {pf:>6.2f} {len(trades):>7} {win_rate:>6.1f} {pnl:>8.1f} {max_dd:>6.1f}")

        total_wr = totals["wins"] / totals["trades"] * 100 if totals["trades"] else 0
        print(f"{label:<15} {'TOTAL':<20} {'':>6} {totals['trades']:>7} {total_wr:>6.1f} {totals['pnl']:>8.1f}")
        print()

    # db.close() no existe (crasheaba con AttributeError al final de cada corrida)
    await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
