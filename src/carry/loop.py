"""
Carry — loop principal.

Un solo loop (a diferencia de la estrategia de funding, que tiene signal+exit):
el carry no necesita chequear SL/TP cada 2 minutos porque no tiene SL/TP. Cada
ciclo (cadencia CARRY_CHECK_INTERVAL):

  1. Cobrar los settlements de funding nuevos de la posición abierta (los que
     aparecieron en funding_rates desde el último cobro).
  2. Decidir (core.decide): entrar / rotar / salir / mantener / quedarse afuera.
  3. Ejecutar la decisión.
  4. Snapshot cada N ciclos.

Cadencia: cada 30 min alcanza de sobra — el funding settlea cada 8h y las
rotaciones son raras. No hay que correr rápido.
"""

from __future__ import annotations

import asyncio
import logging

from src import db
from src.carry import core
from src.shutdown import is_graceful_stop_requested

log = logging.getLogger("alpha_bot.carry.loop")

CARRY_CHECK_INTERVAL = 1800   # 30 minutos
SNAPSHOT_EVERY = 4            # ~cada 2h


async def run_carry_loop(cfg, executor, portfolio, notifier, stop_event,
                         symbols: list[str]):
    cycle = 0
    while not stop_event.is_set():
        try:
            cycle += 1
            await carry_cycle(cfg, executor, portfolio, notifier, symbols)
            if cycle % SNAPSHOT_EVERY == 0:
                open_pos = await executor.get_open_position()
                await portfolio.snapshot(open_pos)
        except Exception as e:
            # No matar el loop por un ciclo fallido (un timeout de Binance no
            # debe tumbar la estrategia); se loguea con traza y se reintenta.
            log.error("Carry cycle error: %s", e, exc_info=True)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=CARRY_CHECK_INTERVAL)
        except TimeoutError:
            pass


async def carry_cycle(cfg, executor, portfolio, notifier, symbols: list[str]):
    open_pos = await executor.get_open_position()

    # 1. Cobrar funding nuevo de la posición abierta.
    if open_pos is not None:
        await _collect_new_settlements(executor, portfolio, open_pos)
        open_pos = await executor.get_open_position()  # refrescar tras cobros

    # Graceful stop: no abrir/rotar nada nuevo; dejar que la posición siga
    # cobrando funding hasta que el dueño decida cerrarla.
    if is_graceful_stop_requested():
        log.info("Graceful stop: carry no abre ni rota (mantiene lo abierto)")
        return

    # 2. Decidir con el funding 30d settled.
    cum30 = await executor.cum_funding_30d(symbols)
    held = open_pos["symbol"] if open_pos else None
    decision = core.decide(held, cum30)
    log.info("Carry decisión: %s — %s", decision.action, decision.reason)

    # 3. Ejecutar.
    if decision.action == "enter":
        notional = portfolio.cash / 2.0  # mitad por pata (delta-neutral)
        pos = await executor.open_carry(decision.target_symbol, notional, decision.reason)
        if pos:
            portfolio.apply_open(float(pos["entry_cost_usd"]))

    elif decision.action == "rotate":
        closed = await executor.close_carry(open_pos, decision.reason)
        if closed:
            portfolio.apply_close(float(closed["net_pnl_usd"]),
                                  float(open_pos["entry_cost_usd"]))
            notional = portfolio.cash / 2.0
            pos = await executor.open_carry(decision.target_symbol, notional, decision.reason)
            if pos:
                portfolio.apply_open(float(pos["entry_cost_usd"]))

    elif decision.action == "exit":
        closed = await executor.close_carry(open_pos, decision.reason)
        if closed:
            portfolio.apply_close(float(closed["net_pnl_usd"]),
                                  float(open_pos["entry_cost_usd"]))

    # hold / stay_out: nada que ejecutar.


async def _collect_new_settlements(executor, portfolio, open_pos: dict):
    """Cobra cada settlement de funding aparecido desde el último cobrado.

    Cómo se evita cobrar dos veces el mismo settlement: contamos cuántas tasas
    settled hay en funding_rates para el par DESDE entry_time, y comparamos con
    funding_settlements ya contabilizados en la posición. La diferencia son los
    settlements nuevos; cobramos esos (los más recientes).
    """
    symbol = open_pos["symbol"]
    already = int(open_pos.get("funding_settlements", 0))
    rows = await db.fetch_all(
        """
        SELECT rate FROM funding_rates
        WHERE symbol = %s AND timestamp > %s
        ORDER BY timestamp ASC
        """,
        (symbol, open_pos["entry_time"]),
    )
    new_rates = [float(r["rate"]) for r in rows[already:]]
    for rate in new_rates:
        pnl = await executor.collect_funding(open_pos, rate)
        portfolio.apply_funding(pnl)
