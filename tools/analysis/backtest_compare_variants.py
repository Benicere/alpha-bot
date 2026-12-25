"""
Compara 3 variantes de configuracion ejecutando un backtest por cada una.

Variantes hardcodeadas hoy:
    1. Baseline: P10/P90, SL 2%, TP 4%, hold 4-48h.
    2. Tight SL: P10/P90, SL 1.5%, TP 3%, hold 4-24h.
    3. Strict percentiles: P5/P95, SL 2%, TP 4%, hold 4-48h.

Cuando usar este vs backtest_single:
- backtest_compare_variants (este): para comparar configs lado a lado.
- backtest_single: para correr UNA config en detalle.

Para una busqueda exhaustiva, usar tools/periodic/sweep.py (mucho mas potente).

NOTA: el nombre viejo "_full" mentia (no era "full" en el sentido de senales
combinadas — solo comparaba 3 configs de funding rate). Renombrado.

Uso:
    .venv/Scripts/python.exe tools/analysis/backtest_compare_variants.py
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import asyncio
import pandas as pd

from src.config import load_config
from src.utils.logging import setup_logging
from src import db
from src.backtest.engine import run_backtest, BacktestConfig


async def main():
    cfg = load_config()
    setup_logging("INFO")
    await db.init_pool(cfg)

    try:
        # Load all data
        print("Loading data...")

        funding_rows = await db.fetch_all(
            "SELECT symbol, timestamp, rate FROM funding_rates ORDER BY symbol, timestamp"
        )
        funding_df = pd.DataFrame(funding_rows)
        funding_df["timestamp"] = pd.to_datetime(funding_df["timestamp"], utc=True)

        candle_rows = await db.fetch_all(
            "SELECT symbol, timestamp, open, high, low, close, volume FROM candles WHERE timeframe = '1h' ORDER BY symbol, timestamp"
        )
        candles_df = pd.DataFrame(candle_rows)
        candles_df["timestamp"] = pd.to_datetime(candles_df["timestamp"], utc=True)

        oi_rows = await db.fetch_all(
            "SELECT symbol, timestamp, oi_notional, price FROM open_interest ORDER BY symbol, timestamp"
        )
        oi_df = pd.DataFrame(oi_rows)
        if not oi_df.empty:
            oi_df["timestamp"] = pd.to_datetime(oi_df["timestamp"], utc=True)

        liq_rows = await db.fetch_all(
            "SELECT symbol, timestamp, side, notional_usd FROM liquidations ORDER BY symbol, timestamp"
        )
        liq_df = pd.DataFrame(liq_rows)
        if not liq_df.empty:
            liq_df["timestamp"] = pd.to_datetime(liq_df["timestamp"], utc=True)

        print(f"  Funding: {len(funding_df)} rows")
        print(f"  Candles: {len(candles_df)} rows")
        print(f"  OI: {len(oi_df)} rows")
        print(f"  Liquidations: {len(liq_df)} rows")

        # === BACKTEST 1: Funding Rate Only (baseline) ===
        print("\n" + "=" * 60)
        print("BACKTEST 1: Funding Rate Mean Reversion (baseline)")
        print("=" * 60)

        config = BacktestConfig(
            initial_capital=1000.0,
            stake_amount=200.0,
            max_open_positions=2,
            stop_loss_pct=2.0,
            take_profit_pct=4.0,
            max_hold_hours=48.0,
            min_hold_hours=4.0,
        )
        result1 = run_backtest(funding_df, candles_df, config)
        print("\n" + result1["report"])

        # === BACKTEST 2: Funding with tighter SL ===
        print("\n" + "=" * 60)
        print("BACKTEST 2: Funding Rate — Tighter SL (1.5%)")
        print("=" * 60)

        config2 = BacktestConfig(
            initial_capital=1000.0,
            stake_amount=200.0,
            max_open_positions=2,
            stop_loss_pct=1.5,
            take_profit_pct=3.0,
            max_hold_hours=24.0,
            min_hold_hours=4.0,
        )
        result2 = run_backtest(funding_df, candles_df, config2)
        print("\n" + result2["report"])

        # === BACKTEST 3: More aggressive percentiles ===
        print("\n" + "=" * 60)
        print("BACKTEST 3: Funding Rate — Stricter Percentiles (P5/P95)")
        print("=" * 60)

        config3 = BacktestConfig(
            initial_capital=1000.0,
            stake_amount=200.0,
            max_open_positions=2,
            stop_loss_pct=2.0,
            take_profit_pct=4.0,
            max_hold_hours=48.0,
            min_hold_hours=4.0,
            percentile_long=5.0,
            percentile_short=95.0,
        )
        result3 = run_backtest(funding_df, candles_df, config3)
        print("\n" + result3["report"])

        # === Summary comparison ===
        print("\n" + "=" * 60)
        print("COMPARISON SUMMARY")
        print("=" * 60)
        for name, r in [("Baseline P10/P90", result1), ("Tight SL 1.5%", result2), ("Strict P5/P95", result3)]:
            m = r["metrics"]
            if m:
                print(f"  {name:25s}: PF={m['profit_factor']:5.2f}  PnL=${m['total_net_pnl']:8.2f}  Trades={m['total_trades']:4d}  WR={m['win_rate']:5.1f}%  DD={m['max_drawdown_pct']:5.2f}%  Edge=${m['edge_per_trade_usd']:.2f}")
            else:
                print(f"  {name:25s}: No trades")

    finally:
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
