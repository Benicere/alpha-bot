"""
Paper Trading Performance Report.

Checks all Phase 4 go-live criteria and prints a summary.
Usage: .venv/Scripts/python.exe run_report.py
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import asyncio
from datetime import datetime, UTC

from src.config import load_config
from src.utils.logging import setup_logging
from src import db


async def main():
    cfg = load_config()
    setup_logging("INFO")
    await db.init_pool(cfg)

    try:
        print("=" * 60)
        print("  ALPHA BOT — PAPER TRADING PERFORMANCE REPORT")
        print(f"  Generated: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}")
        print("=" * 60)

        # --- Trade Stats ---
        stats = await db.fetch_one("""
            SELECT
                COUNT(*) as total_trades,
                COUNT(*) FILTER (WHERE pnl_usd > 0) as wins,
                COUNT(*) FILTER (WHERE pnl_usd <= 0) as losses,
                COALESCE(SUM(pnl_usd), 0) as total_pnl,
                COALESCE(SUM(fees_usd), 0) as total_fees,
                COALESCE(AVG(pnl_usd), 0) as avg_pnl,
                COALESCE(SUM(GREATEST(pnl_usd, 0)), 0) as gross_profit,
                COALESCE(SUM(ABS(LEAST(pnl_usd, 0))), 0) as gross_loss,
                COALESCE(AVG(GREATEST(pnl_usd, 0)) FILTER (WHERE pnl_usd > 0), 0) as avg_win,
                COALESCE(AVG(ABS(LEAST(pnl_usd, 0))) FILTER (WHERE pnl_usd <= 0), 0) as avg_loss,
                MIN(entry_time) as first_trade,
                MAX(exit_time) as last_trade
            FROM trades
            WHERE exit_time IS NOT NULL AND is_paper = TRUE
        """)

        total = stats["total_trades"]
        wins = stats["wins"]
        losses = stats["losses"]
        win_rate = (wins / total * 100) if total > 0 else 0
        pf = (stats["gross_profit"] / stats["gross_loss"]) if stats["gross_loss"] > 0 else 0
        edge = stats["avg_pnl"]

        # Days trading
        if stats["first_trade"] and stats["last_trade"]:
            trading_days = (stats["last_trade"] - stats["first_trade"]).total_seconds() / 86400
        else:
            trading_days = 0

        print("\n--- TRADE STATISTICS ---")
        print(f"  Total trades:     {total}")
        print(f"  Wins / Losses:    {wins} / {losses}")
        print(f"  Win rate:         {win_rate:.1f}%")
        print(f"  Total PnL:        ${stats['total_pnl']:.2f}")
        print(f"  Total fees:       ${stats['total_fees']:.2f}")
        print(f"  Net PnL:          ${stats['total_pnl']:.2f}")
        print(f"  Profit Factor:    {pf:.2f}")
        print(f"  Edge/trade:       ${edge:.2f}")
        print(f"  Avg win:          ${stats['avg_win']:.2f}")
        print(f"  Avg loss:         ${stats['avg_loss']:.2f}")
        print(f"  Trading period:   {trading_days:.0f} days")

        # --- Portfolio ---
        port = await db.fetch_one("""
            SELECT
                equity, cash, drawdown_pct, peak_equity
            FROM portfolio_snapshots
            WHERE is_paper = TRUE
            ORDER BY timestamp DESC LIMIT 1
        """)

        max_dd = await db.fetch_one(
            "SELECT COALESCE(MAX(drawdown_pct), 0) as max_dd FROM portfolio_snapshots WHERE is_paper = TRUE"
        )

        if port:
            print("\n--- PORTFOLIO ---")
            print(f"  Current equity:   ${port['equity']:.2f}")
            print(f"  Cash:             ${port['cash']:.2f}")
            print(f"  Peak equity:      ${port['peak_equity']:.2f}")
            print(f"  Current DD:       {port['drawdown_pct']:.1f}%")
            print(f"  Max DD ever:      {max_dd['max_dd']:.1f}%")

        # --- Open positions ---
        open_pos = await db.fetch_all(
            "SELECT symbol, side, entry_price, entry_time FROM trades WHERE exit_time IS NULL ORDER BY entry_time"
        )
        print(f"\n--- OPEN POSITIONS ({len(open_pos)}) ---")
        for p in open_pos:
            hours = (datetime.now(UTC) - p["entry_time"]).total_seconds() / 3600
            print(f"  {p['side']:5s} {p['symbol']:20s} @ {p['entry_price']:.4f}  ({hours:.1f}h open)")

        # --- Exit reasons ---
        if total > 0:
            reasons = await db.fetch_all("""
                SELECT exit_reason, COUNT(*) as cnt,
                       ROUND(AVG(pnl_usd)::numeric, 2) as avg_pnl
                FROM trades
                WHERE exit_time IS NOT NULL AND is_paper = TRUE
                GROUP BY exit_reason ORDER BY cnt DESC
            """)
            print("\n--- EXIT REASONS ---")
            for r in reasons:
                print(f"  {r['exit_reason']:15s}: {r['cnt']:4d} trades  avg PnL=${r['avg_pnl']}")

        # --- By symbol ---
        if total > 0:
            by_symbol = await db.fetch_all("""
                SELECT
                    REPLACE(REPLACE(symbol, '/USDT:USDT', ''), '/USDT', '') as sym,
                    COUNT(*) as trades,
                    ROUND(SUM(pnl_usd)::numeric, 2) as pnl,
                    ROUND(AVG(pnl_usd)::numeric, 2) as avg_pnl
                FROM trades
                WHERE exit_time IS NOT NULL AND is_paper = TRUE
                GROUP BY symbol ORDER BY pnl DESC
                LIMIT 10
            """)
            print("\n--- TOP SYMBOLS BY PNL ---")
            for s in by_symbol:
                print(f"  {s['sym']:10s}: {s['trades']:3d} trades  PnL=${s['pnl']}  avg=${s['avg_pnl']}")

        # --- GO-LIVE CHECKLIST ---
        print(f"\n{'=' * 60}")
        print("  GO-LIVE CHECKLIST")
        print(f"{'=' * 60}")

        criteria = [
            ("Min 30 trades", total >= 30, f"{total}/30"),
            ("Profit Factor > 1.3", pf > 1.3, f"{pf:.2f}/1.30"),
            ("Edge > $1.00/trade", edge > 1.0, f"${edge:.2f}/$1.00"),
            ("Max Drawdown < 15%", (max_dd["max_dd"] if max_dd else 0) < 15, f"{max_dd['max_dd'] if max_dd else 0:.1f}%/15%"),
            ("Min 30 days", trading_days >= 30, f"{trading_days:.0f}/30"),
        ]

        all_pass = True
        for name, passed, progress in criteria:
            status = "PASS" if passed else "PENDING"
            if not passed:
                all_pass = False
            icon = "[+]" if passed else "[ ]"
            print(f"  {icon} {name:25s} {progress:15s} {status}")

        print()
        if all_pass:
            print("  >>> ALL CRITERIA MET — Ready for live trading! <<<")
            print("  Change paper_trading.enabled to false in config.yaml")
            print("  and add Binance API keys to .env")
        else:
            print("  >>> NOT READY — Keep paper trading <<<")

        print("=" * 60)

    finally:
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
