"""
Trend — contabilidad del portafolio (equity, efectivo, tenencias, snapshots).

LECCIÓN APLICADA DEL CARRY: el portfolio del carry reconstruía el efectivo
sumando solo lo realizado, así que el costo de entrada de la posición abierta
—que vivía únicamente en memoria— se borraba en cada reinicio. Con 30 reinicios
por OOM, el equity mostrado se despegó del real.

Acá TODO el estado se deriva de `trend_trades`, que es la única fuente de
verdad: cada orden ejecutada queda registrada con su costo, y el efectivo y las
tenencias se reconstruyen sumando esa tabla. Un reinicio no puede perder nada
porque no hay nada guardado solo en memoria.
"""

from __future__ import annotations

import logging
from datetime import datetime, UTC

from src import db

log = logging.getLogger("alpha_bot.trend.portfolio")


class TrendPortfolio:
    def __init__(self, initial_balance: float, is_paper: bool = True):
        self.initial_balance = float(initial_balance)
        self.is_paper = is_paper
        self.cash = float(initial_balance)
        self.holdings: dict[str, float] = {}     # símbolo -> cantidad
        self.peak_equity = float(initial_balance)

    async def init(self):
        """Reconstruye efectivo y tenencias desde trend_trades (autoritativo)."""
        rows = await db.fetch_all(
            "SELECT symbol, side, usd_amount, quantity, fee_usd "
            "FROM trend_trades WHERE is_paper = %s ORDER BY id", (self.is_paper,))

        cash = self.initial_balance
        holdings: dict[str, float] = {}
        for r in rows or []:
            usd, qty, fee = float(r["usd_amount"]), float(r["quantity"]), float(r["fee_usd"])
            if r["side"] == "BUY":
                cash -= usd + fee
                holdings[r["symbol"]] = holdings.get(r["symbol"], 0.0) + qty
            else:
                cash += usd - fee
                holdings[r["symbol"]] = holdings.get(r["symbol"], 0.0) - qty

        self.cash = cash
        self.holdings = {s: q for s, q in holdings.items() if abs(q) > 1e-12}

        # El pico se reconstruye mirando DOS cosas y quedandose con la mayor:
        # el peak_equity guardado y el MAXIMO EQUITY que se haya registrado.
        #
        # POR QUE LAS DOS (F1-C, medido el 10/09/2026): peak_equity es un
        # acumulador, y un acumulador se pierde si el snapshot que lo llevaba
        # nunca se escribio —porque el proceso murio antes, por ejemplo—. El
        # equity de cada fila, en cambio, es un hecho: paso y quedo anotado.
        #
        # Cuanto costaba: con el bot en un pico de $2.799 y el proceso muerto
        # antes de guardarlo, tras reiniciar recordaba $2.000. Con BTC cayendo a
        # 40.000 el drawdown REAL era 35,7% y el REPORTADO 10,1%. El criterio de
        # riesgo "caida maxima < 35%" no se disparaba: un freno que no frena.
        #
        # Sigue sin ser perfecto: si el pico ocurrio ENTRE dos snapshots, no
        # quedo registrado en ningun lado y no hay forma de recuperarlo. Esto
        # achica la ventana de una hora a cero snapshots perdidos, no la elimina.
        peak = await db.fetch_one(
            "SELECT GREATEST(COALESCE(MAX(peak_equity), 0), COALESCE(MAX(equity), 0))"
            " AS p FROM trend_snapshots WHERE is_paper = %s",
            (self.is_paper,))
        if peak and peak["p"]:
            self.peak_equity = max(self.peak_equity, float(peak["p"]))

        log.info("TrendPortfolio: $%.2f inicial | %d órdenes -> efectivo $%.2f | "
                 "tenencias %s | peak $%.2f", self.initial_balance, len(rows or []),
                 self.cash, self.holdings or "(ninguna)", self.peak_equity)

    def equity(self, prices: dict[str, float]) -> float:
        """Efectivo + tenencias valuadas a precio de mercado."""
        total = self.cash
        for sym, qty in self.holdings.items():
            px = prices.get(sym)
            if px:
                total += qty * px
        return total

    def current_weights(self, prices: dict[str, float]) -> dict[str, float]:
        """Fracción del equity que hay hoy en cada activo."""
        eq = self.equity(prices)
        if eq <= 0:
            return {s: 0.0 for s in self.holdings}
        return {s: (q * prices.get(s, 0.0)) / eq for s, q in self.holdings.items()}

    def apply_fill(self, symbol: str, side: str, usd: float, qty: float, fee: float):
        """Actualiza el estado en memoria tras una orden (la DB ya la registró)."""
        if side == "BUY":
            self.cash -= usd + fee
            self.holdings[symbol] = self.holdings.get(symbol, 0.0) + qty
        else:
            self.cash += usd - fee
            self.holdings[symbol] = self.holdings.get(symbol, 0.0) - qty
        if abs(self.holdings.get(symbol, 0.0)) < 1e-12:
            self.holdings.pop(symbol, None)

    async def snapshot(self, prices: dict[str, float], decision=None):
        eq = self.equity(prices)
        self.peak_equity = max(self.peak_equity, eq)
        dd = (self.peak_equity - eq) / self.peak_equity * 100 if self.peak_equity > 0 else 0.0
        invertido = sum(q * prices.get(s, 0.0) for s, q in self.holdings.items())

        await db.execute(
            """
            INSERT INTO trend_snapshots
                (timestamp, equity, cash, invested_usd, exposure_pct, peak_equity,
                 drawdown_pct, vol_scale, realized_vol, signals, is_paper)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (datetime.now(UTC), eq, self.cash, invertido,
             (invertido / eq * 100) if eq > 0 else 0.0, self.peak_equity, round(dd, 3),
             decision.vol_scale if decision else None,
             decision.realized_vol if decision else None,
             ",".join(s for s, v in decision.signals.items() if v) if decision else None,
             self.is_paper),
        )
        log.info("Snapshot: equity=$%.2f efectivo=$%.2f invertido=$%.2f DD=%.2f%%",
                 eq, self.cash, invertido, dd)
        return eq
