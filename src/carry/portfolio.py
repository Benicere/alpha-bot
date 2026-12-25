"""
Carry — tracking de equity y snapshots.

Equivalente al portfolio de la estrategia de funding, pero para el carry:
el equity es cash + capital comprometido + funding cobrado de la posición
abierta. Tabla propia (carry_snapshots) por la misma razón de separación que
carry_positions (Mandamiento 1/3). Reconstruye el cash desde la DB en cada
arranque (autoritativo, igual que el portfolio de funding).
"""

from __future__ import annotations

import logging
from datetime import datetime, UTC

from src import db

log = logging.getLogger("alpha_bot.carry.portfolio")


class CarryPortfolio:
    def __init__(self, initial_balance: float, is_paper: bool = True):
        self.initial_balance = initial_balance
        self.is_paper = is_paper
        self.cash = initial_balance
        self.peak_equity = initial_balance

    async def init(self):
        """Reconstruye cash = inicial + netos realizados (autoritativo)."""
        row = await db.fetch_one(
            "SELECT COALESCE(SUM(net_pnl_usd), 0) AS realized "
            "FROM carry_positions WHERE exit_time IS NOT NULL AND is_paper = %s",
            (self.is_paper,),
        )
        realized = float(row["realized"]) if row else 0.0
        self.cash = self.initial_balance + realized
        peak = await db.fetch_one(
            "SELECT MAX(peak_equity) AS peak FROM carry_snapshots WHERE is_paper = %s",
            (self.is_paper,),
        )
        if peak and peak["peak"]:
            self.peak_equity = float(peak["peak"])
        log.info("CarryPortfolio init: $%.2f inicial + $%.2f realizado → cash=$%.2f (peak=$%.2f)",
                 self.initial_balance, realized, self.cash, self.peak_equity)

    async def equity(self, open_pos: dict | None) -> float:
        """cash + funding cobrado de la posición abierta (las 2 patas son
        delta-neutral: su valor de mercado neto es ~el capital comprometido,
        que ya está en cash como 'reservado'). En paper modelamos el equity
        como cash + funding acumulado de la posición viva."""
        if open_pos is None:
            return self.cash
        return self.cash + float(open_pos.get("funding_collected_usd", 0.0))

    async def snapshot(self, open_pos: dict | None):
        eq = await self.equity(open_pos)
        self.peak_equity = max(self.peak_equity, eq)
        dd = (self.peak_equity - eq) / self.peak_equity * 100 if self.peak_equity > 0 else 0.0
        total_funding = await db.fetch_required(
            "SELECT COALESCE(SUM(funding_collected_usd),0) AS f "
            "FROM carry_positions WHERE is_paper = %s",
            (self.is_paper,),
        )
        now = datetime.now(UTC)
        await db.execute(
            """
            INSERT INTO carry_snapshots
                (timestamp, equity, cash, held_symbol, funding_collected_total,
                 peak_equity, drawdown_pct, is_paper)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (now, eq, self.cash, open_pos["symbol"] if open_pos else None,
             float(total_funding["f"]), self.peak_equity, round(dd, 3), self.is_paper),
        )
        log.info("Carry snapshot: equity=$%.2f cash=$%.2f held=%s DD=%.2f%%",
                 eq, self.cash, open_pos["symbol"] if open_pos else "-", dd)

    def apply_open(self, entry_cost: float):
        """La entrada paga su media rotación (sale del cash)."""
        self.cash -= entry_cost

    def apply_close(self, net_pnl: float, entry_cost: float):
        """Al cerrar: el cash ya descontó entry_cost al abrir; ahora se suma el
        neto realizado MENOS lo ya descontado para no contarlo dos veces.
        net_pnl = funding - entry_cost - exit_cost, y entry_cost ya salió del
        cash en apply_open, así que reponemos entry_cost y aplicamos el neto."""
        self.cash += net_pnl + entry_cost

    def apply_funding(self, pnl: float):
        """Cada funding cobrado entra al cash al momento del settlement."""
        self.cash += pnl
