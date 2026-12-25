"""
Portfolio Tracker.

Tracks equity, cash, unrealized PnL, and saves periodic snapshots.
Also maintains benchmark comparisons for honest performance assessment.
"""

import logging
from datetime import datetime, UTC

from src import db

log = logging.getLogger("alpha_bot.execution.portfolio")


class Portfolio:
    """Tracks portfolio state and saves snapshots to DB."""

    def __init__(self, initial_balance: float, is_paper: bool = True):
        self.initial_balance = initial_balance
        self.is_paper = is_paper
        self.cash = initial_balance
        self.peak_equity = initial_balance
        self._initialized = False

    async def init(self):
        """Reconstruct cash from trade history (always authoritative)."""
        # Always reconstruct from DB — snapshots can be stale if bot crashed
        pnl_row = await db.fetch_required(
            "SELECT COALESCE(SUM(pnl_usd), 0) as total_pnl "
            "FROM trades WHERE exit_time IS NOT NULL AND is_paper = %s",
            (self.is_paper,),
        )
        total_pnl = pnl_row["total_pnl"] if pnl_row else 0
        self.cash = self.initial_balance + total_pnl

        # Deduct stakes of open trades.
        # Leemos stake_usd del metadata (la misma fuente que get_open_trades y
        # get_equity), NO entry_price*quantity (= notional). En 1x sin leverage
        # notional == stake, pero usar dos fórmulas distintas para el mismo número
        # es una bomba dormida: si alguna vez cambia el cálculo de quantity,
        # init() divergiría en silencio del resto del portfolio. Fix 08/06/2026.
        import json
        open_rows = await db.fetch_all(
            "SELECT id, entry_price, quantity, metadata FROM trades "
            "WHERE exit_time IS NULL AND is_paper = %s",
            (self.is_paper,),
        )
        reserved = 0.0
        for r in open_rows:
            meta = r.get("metadata") or {}
            if isinstance(meta, str):
                meta = json.loads(meta)
            if "stake_usd" in meta:
                reserved += meta["stake_usd"]
            else:
                # Fallback para trades viejos sin stake_usd en metadata (pre-27/05).
                log.warning(
                    "Trade id=%s sin stake_usd en metadata, usando notional=entry*qty como fallback",
                    r.get("id"),
                )
                reserved += r["entry_price"] * r["quantity"]
        if reserved > 0:
            self.cash -= reserved

        # Restore peak equity from snapshots (or use initial balance)
        peak_row = await db.fetch_required(
            "SELECT MAX(peak_equity) as peak FROM portfolio_snapshots "
            "WHERE is_paper = %s",
            (self.is_paper,),
        )
        if peak_row and peak_row["peak"]:
            self.peak_equity = peak_row["peak"]

        log.info("Portfolio init: $%.2f initial + $%.2f PnL - $%.2f reserved → cash=$%.2f (peak=$%.2f)",
                 self.initial_balance, total_pnl, reserved, self.cash, self.peak_equity)

        self._initialized = True

    async def get_equity(self, executor) -> float:
        """
        Calculate total equity = cash + stakes_in_play + unrealized PnL.

        Cash already has open stakes deducted, so we add them back
        along with their unrealized PnL to get true equity.
        """
        open_trades = await executor.get_open_trades()
        positions_value = 0.0

        for trade in open_trades:
            stake = trade["stake_usd"]
            price = await executor.get_current_price(trade["symbol"])
            if price is None:
                positions_value += stake  # Assume flat if no price
                continue

            if trade["side"] == "LONG":
                pnl_pct = (price - trade["entry_price"]) / trade["entry_price"]
            else:
                pnl_pct = (trade["entry_price"] - price) / trade["entry_price"]

            positions_value += stake + (stake * pnl_pct)

        equity = self.cash + positions_value
        return equity

    def record_trade_open(self, stake_usd: float):
        """Reserve cash when opening a trade."""
        self.cash -= stake_usd
        log.info("Trade opened: reserved $%.2f → cash=$%.2f", stake_usd, self.cash)

    async def record_trade_close(self, stake_usd: float, pnl_usd: float):
        """Return stake + PnL to cash when closing a trade."""
        self.cash += stake_usd + pnl_usd
        log.info("Trade closed: returned $%.2f + PnL $%.2f → cash=$%.2f",
                 stake_usd, pnl_usd, self.cash)

    async def take_snapshot(self, executor):
        """Save current portfolio state to DB."""
        open_trades = await executor.get_open_trades()
        positions_value = 0.0
        unrealized = 0.0

        for trade in open_trades:
            stake = trade["stake_usd"]
            price = await executor.get_current_price(trade["symbol"])
            if price is None:
                positions_value += stake
                continue
            if trade["side"] == "LONG":
                pnl_pct = (price - trade["entry_price"]) / trade["entry_price"]
            else:
                pnl_pct = (trade["entry_price"] - price) / trade["entry_price"]
            pnl = stake * pnl_pct
            unrealized += pnl
            positions_value += stake + pnl

        equity = self.cash + positions_value
        self.peak_equity = max(self.peak_equity, equity)
        drawdown_pct = (self.peak_equity - equity) / self.peak_equity * 100 if self.peak_equity > 0 else 0

        now = datetime.now(UTC)
        await db.execute(
            """
            INSERT INTO portfolio_snapshots
                (timestamp, equity, cash, unrealized_pnl, open_positions,
                 drawdown_pct, peak_equity, is_paper)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (now, equity, self.cash, unrealized, len(open_trades),
             round(drawdown_pct, 2), self.peak_equity, self.is_paper),
        )

        log.info("Snapshot: equity=$%.2f cash=$%.2f unrealized=$%.2f positions=%d DD=%.1f%%",
                 equity, self.cash, unrealized, len(open_trades), drawdown_pct)

        return {
            "equity": equity,
            "cash": self.cash,
            "unrealized_pnl": unrealized,
            "open_positions": len(open_trades),
            "drawdown_pct": drawdown_pct,
            "peak_equity": self.peak_equity,
        }

    async def save_benchmark(self, executor):
        """Save benchmark comparison point (BTC hold, ETH hold)."""
        btc_price = await executor.get_current_price("BTC/USDT:USDT")
        eth_price = await executor.get_current_price("ETH/USDT:USDT")
        equity = await self.get_equity(executor)

        # Get initial prices for hold comparison
        initial = await db.fetch_one(
            "SELECT btc_price, eth_price FROM benchmarks ORDER BY timestamp ASC LIMIT 1"
        )

        btc_hold = None
        eth_hold = None

        if initial and initial["btc_price"] and btc_price:
            btc_hold = self.initial_balance * (btc_price / initial["btc_price"])
        if initial and initial["eth_price"] and eth_price:
            eth_hold = self.initial_balance * (eth_price / initial["eth_price"])

        now = datetime.now(UTC)
        await db.execute(
            """
            INSERT INTO benchmarks (timestamp, btc_price, eth_price,
                                     portfolio_equity, btc_hold_value, eth_hold_value)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (now, btc_price, eth_price, equity, btc_hold, eth_hold),
        )

    async def get_summary(self, executor) -> dict:
        """Get current portfolio summary."""
        equity = await self.get_equity(executor)
        total_return = (equity - self.initial_balance) / self.initial_balance * 100
        drawdown = (self.peak_equity - equity) / self.peak_equity * 100 if self.peak_equity > 0 else 0

        # Count trades
        stats = await db.fetch_required(
            """
            SELECT
                COUNT(*) as total_trades,
                COUNT(*) FILTER (WHERE pnl_usd > 0) as wins,
                COALESCE(SUM(pnl_usd), 0) as total_pnl,
                COALESCE(SUM(fees_usd), 0) as total_fees
            FROM trades WHERE exit_time IS NOT NULL AND is_paper = %s
            """,
            (self.is_paper,),
        )

        return {
            "equity": round(equity, 2),
            "cash": round(self.cash, 2),
            "initial_balance": self.initial_balance,
            "total_return_pct": round(total_return, 2),
            "peak_equity": round(self.peak_equity, 2),
            "drawdown_pct": round(drawdown, 2),
            "total_trades": stats["total_trades"],
            "wins": stats["wins"],
            "win_rate": round(stats["wins"] / stats["total_trades"] * 100, 1) if stats["total_trades"] > 0 else 0,
            "total_pnl": round(stats["total_pnl"], 2),
            "total_fees": round(stats["total_fees"], 2),
        }
