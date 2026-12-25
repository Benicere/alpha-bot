"""
Exit loop: chequea SL/TP/time cada 2 minutos y llena slots libres con la mejor senal.

Por que cada 2 minutos:
Antes los exits se chequeaban cada 1h (al mismo ritmo que el signal loop).
Eso significaba que un SL podia activarse "tarde": el precio cruzaba el nivel,
seguia bajando, y cuando el bot se daba cuenta cerraba al precio de mercado
(no al del SL). Con cadencia de 2 minutos cierra al precio del SL como si
fuese un stop order del exchange — paper se acerca a live.
"""

import asyncio
import logging
from datetime import datetime, UTC

from src import db
from src.shutdown import is_graceful_stop_requested
from src.loops.daily_summary import build_daily_summary

log = logging.getLogger("alpha_bot.loops.exit")

EXIT_CHECK_INTERVAL = 120  # 2 minutos


async def run_exit_loop(
    cfg, signal_cfg, executor, risk_mgr, portfolio,
    cached_signals, notifier, stop_event,
):
    """Loop infinito hasta stop_event. Tres responsabilidades por ciclo:
    1. Cerrar posiciones que toquen SL/TP/time.
    2. Llenar slots libres con la mejor senal cacheada.
    3. Mantener snapshots/benchmarks/resumen-diario.
    """
    snapshot_counter = 0
    last_summary_date = datetime.now(UTC).date()

    while not stop_event.is_set():
        try:
            snapshot_counter += 1
            now = datetime.now(UTC)

            await exit_cycle(
                cfg, signal_cfg, executor, risk_mgr, portfolio,
                cached_signals, notifier, stop_event,
            )

            # Snapshot del portfolio cada 15 ciclos (~30 min) — granularidad
            # suficiente para Grafana sin saturar la tabla.
            if snapshot_counter % 15 == 0:
                try:
                    await portfolio.take_snapshot(executor)
                except Exception as e:
                    log.error("Snapshot error: %s", e)

            # Benchmark vs BTC hold cada 180 ciclos (~6 hs).
            if snapshot_counter % 180 == 0:
                try:
                    await portfolio.save_benchmark(executor)
                except Exception as e:
                    log.error("Benchmark error: %s", e)

            # Resumen diario al cambiar de dia UTC.
            today = now.date()
            if today > last_summary_date:
                if notifier:
                    try:
                        summary = await build_daily_summary(portfolio, executor, cfg)
                        await notifier.notify_daily_summary(summary)
                    except Exception as e:
                        log.error("Daily summary error: %s", e)
                last_summary_date = today

        except Exception as e:
            log.error("Exit cycle error: %s", e, exc_info=True)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=EXIT_CHECK_INTERVAL)
        except TimeoutError:
            pass


async def exit_cycle(
    cfg, signal_cfg, executor, risk_mgr, portfolio,
    cached_signals, notifier, stop_event,
):
    """Un ciclo: chequea exits, eventualmente abre nuevos trades."""
    # 1. Cerrar lo que corresponda
    open_trades = await executor.get_open_trades()
    closed_trades = []
    if open_trades:
        max_hold = signal_cfg["funding_rate"].get("max_hold_hours", 48)
        min_hold = signal_cfg["funding_rate"].get("min_hold_hours", 0)
        closed_trades = await executor.check_exits(
            open_trades, max_hold_hours=max_hold, min_hold_hours=min_hold,
        )

        for t in closed_trades:
            if "pnl_usd" in t:
                await portfolio.record_trade_close(t["stake_usd"], t["pnl_usd"])

            # Si fue stop_loss, podria disparar el freeze del par
            symbol = t.get("symbol", "")
            exit_reason = t.get("exit_reason", "")
            if symbol and exit_reason:
                frozen = await risk_mgr.check_and_freeze_pair(symbol, exit_reason)
                if frozen and notifier:
                    try:
                        from src.execution.risk import CONSECUTIVE_SL_FREEZE
                        await notifier.notify_pair_frozen(symbol, CONSECUTIVE_SL_FREEZE)
                    except Exception as e:
                        log.warning("Telegram notify_pair_frozen failed: %s", e)

    # 2. Graceful shutdown: si pidieron STOP, no abrimos nuevos trades.
    # Si ademas no quedan posiciones abiertas, terminamos el loop.
    if is_graceful_stop_requested():
        remaining = await executor.get_open_trades()
        if not remaining:
            log.info("Graceful shutdown: all positions closed. Stopping bot.")
            if notifier:
                try:
                    await notifier.notify_bot_stopped(
                        "Graceful shutdown complete — all positions closed."
                    )
                except Exception as e:
                    log.warning("Telegram notify_bot_stopped failed: %s", e)
            stop_event.set()
            return
        log.info(
            "Graceful shutdown: waiting for %d open position(s) to close...",
            len(remaining),
        )
        return  # NO abrir nuevos trades

    # 3. Llenar slots libres
    if not cached_signals:
        return

    open_trades = await executor.get_open_trades()
    open_count = len(open_trades)
    max_positions = cfg["risk"]["max_open_positions"]
    free_slots = max_positions - open_count
    if free_slots <= 0:
        return

    equity = await portfolio.get_equity(executor)

    # Fee fraccional por trade (taker + slippage), para ajustar el equity local
    # tras cada apertura sin re-query (ver nota abajo).
    fee_frac = (
        cfg["fees"]["taker_pct"] + cfg["fees"]["slippage_pct"]
    ) / 100 if "fees" in cfg else 0.0

    # IDs de senales recientes para linkear el trade con su senal en DB.
    # La query viene en orden DESC (mas nueva primero); iteramos REVERSED para
    # que en el dict gane la senal MAS NUEVA de cada (symbol, direction) — sin
    # el reversed, las filas viejas pisaban a las nuevas y el trade quedaba
    # linkeado a una senal de ciclos anteriores (dato de auditoria/ML sucio).
    recent_sigs = await db.fetch_all(
        "SELECT id, symbol, direction FROM signals ORDER BY id DESC LIMIT %s",
        (len(cached_signals) * 2,),
    )
    sig_id_map = {(r["symbol"], r["direction"]): r["id"] for r in reversed(recent_sigs)}

    # Iterar senales por strength descendente, abrir las que pasen risk checks.
    #
    # `equity` se recalcula localmente tras cada apertura: al abrir un trade el
    # stake sale del cash pero entra como posicion (neto cero), asi que el equity
    # solo baja por el fee de entrada. Restar el fee mantiene el cap de sizing
    # (compute_stake) y los risk checks de drawdown consistentes con el equity
    # real cuando se abren varios trades en el mismo ciclo, sin pagar un
    # get_equity() (con llamadas a Binance) por iteracion. Fix 08/06/2026.
    slots_filled = 0
    for sig in cached_signals:
        if slots_filled >= free_slots:
            break

        allowed, reason = await risk_mgr.can_open_trade(sig.symbol, equity, executor)
        if not allowed:
            log.info("Trade blocked for %s: %s", sig.symbol, reason)
            if notifier and "circuit_breaker" in reason.lower():
                cooldown = cfg["risk"].get("circuit_breaker_cooldown_hours", 24)
                try:
                    await notifier.notify_circuit_breaker(reason, cooldown)
                except Exception as e:
                    log.warning("Telegram notify_circuit_breaker failed: %s", e)
            continue

        cash = portfolio.cash
        current_open = open_count + slots_filled
        stake = risk_mgr.compute_stake(cash, current_open, equity)

        if stake < 10:
            log.warning("Stake too small ($%.2f) — skipping", stake)
            continue

        signal_id = sig_id_map.get((sig.symbol, sig.direction.value))

        trade = await executor.open_position(
            symbol=sig.symbol,
            direction=sig.direction.value,
            stake_usd=stake,
            signal_id=signal_id,
            stop_loss_pct=signal_cfg["funding_rate"].get("stop_loss_pct", 2.0),
            take_profit_pct=signal_cfg["funding_rate"].get("take_profit_pct", 4.0),
            equity_usd=equity,
        )

        if trade:
            portfolio.record_trade_open(stake)
            equity -= stake * fee_frac  # el equity baja solo por el fee de entrada
            log.info(
                "Trade opened: %s %s $%.2f (strength=%.2f)",
                sig.direction.value, sig.symbol, stake, sig.strength,
            )
            slots_filled += 1
