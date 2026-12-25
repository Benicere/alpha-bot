"""
Manual Trade Tool — Alpha Bot

Permite abrir o cerrar posiciones manualmente, saltando las señales automáticas.
Útil cuando tenés información externa sobre un par (noticias, contexto del proyecto, etc.)

Uso:
    # Abrir posición LONG en RUNE con stake de $200
    .venv/Scripts/python.exe manual_trade.py open RUNE/USDT:USDT LONG 200

    # Abrir posición SHORT con SL/TP custom
    .venv/Scripts/python.exe manual_trade.py open RUNE/USDT:USDT SHORT 200 --sl 2.0 --tp 6.0

    # Cerrar posición abierta en RUNE
    .venv/Scripts/python.exe manual_trade.py close RUNE/USDT:USDT

    # Ver posiciones abiertas y señales actuales
    .venv/Scripts/python.exe manual_trade.py status

    # Descongelar un par manualmente
    .venv/Scripts/python.exe manual_trade.py unfreeze ARIA/USDT:USDT

IMPORTANTE:
    - El bot sigue corriendo en paralelo. Este script NO lo detiene.
    - Las posiciones abiertas manualmente se cierran igual por SL/TP/time por el exit loop.
    - El stake se descuenta del cash del portfolio igual que un trade automático.
"""

import asyncio
import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src import db
from src.config import load_config
from src.execution.executor import Executor
from src.execution.portfolio import Portfolio


async def cmd_open(args, cfg, executor, portfolio):
    symbol = args.symbol
    direction = args.direction.upper()
    stake = args.stake
    sl_pct = args.sl or cfg["signals"]["funding_rate"]["stop_loss_pct"]
    tp_pct = args.tp or cfg["signals"]["funding_rate"]["take_profit_pct"]

    if direction not in ("LONG", "SHORT"):
        print(f"Error: dirección debe ser LONG o SHORT, no '{direction}'")
        return

    # Check if already have open position in this symbol
    row = await db.fetch_one(
        "SELECT id FROM trades WHERE symbol = %s AND exit_time IS NULL",
        (symbol,),
    )
    if row:
        print(f"Ya hay una posición abierta en {symbol}. Cerrala primero.")
        return

    # Get current equity for display
    equity = await portfolio.get_equity(executor)
    print(f"Equity actual: ${equity:.2f} | Cash: ${portfolio.cash:.2f}")

    if stake > portfolio.cash:
        print(f"Stake ${stake} supera el cash disponible ${portfolio.cash:.2f}")
        return

    print(f"\nAbriendo {direction} en {symbol}:")
    print(f"  Stake: ${stake}")
    print(f"  SL: {sl_pct}% | TP: {tp_pct}%")

    trade = await executor.open_position(
        symbol=symbol,
        direction=direction,
        stake_usd=stake,
        signal_id=None,
        stop_loss_pct=sl_pct,
        take_profit_pct=tp_pct,
    )

    if trade:
        portfolio.record_trade_open(stake)
        print(f"\nTrade abierto OK — ID: {trade.get('id')}")
        print(f"  Entry price: {trade.get('entry_price')}")
        print(f"  SL: {trade.get('stop_loss')} | TP: {trade.get('take_profit')}")
    else:
        print("Error: no se pudo abrir el trade. Ver logs del bot.")


async def cmd_close(args, cfg, executor, portfolio):
    symbol = args.symbol

    import json
    row = await db.fetch_one(
        "SELECT id, side, entry_price, quantity, metadata FROM trades "
        "WHERE symbol = %s AND exit_time IS NULL",
        (symbol,),
    )
    if not row:
        print(f"No hay posición abierta en {symbol}")
        return

    price = await executor.get_current_price(symbol)
    if not price:
        print(f"No se pudo obtener precio actual de {symbol}")
        return

    print(f"Cerrando {row['side']} en {symbol} a precio ${price:.6f}")

    # Force close by setting exit directly
    import datetime
    now = datetime.datetime.now(datetime.UTC)
    entry = float(row["entry_price"])

    # Stake desde metadata (misma fuente que executor/portfolio). El fallback
    # a notional (entry*qty) solo aplica a trades pre-27/05 sin stake_usd.
    meta = row.get("metadata") or {}
    if isinstance(meta, str):
        meta = json.loads(meta)
    if "stake_usd" in meta:
        stake = float(meta["stake_usd"])
    else:
        stake = entry * float(row["quantity"])
        print(f"AVISO: trade sin stake_usd en metadata — uso notional ${stake:.2f} como fallback")

    if row["side"] == "LONG":
        pnl_pct = (price - entry) / entry
    else:
        pnl_pct = (entry - price) / entry

    # Fees desde config (Mandamiento 1) — round trip = 2 lados taker+slippage.
    # Antes hardcodeaba 0.0008 (0.08%), un valor viejo: el real es 0.14%.
    fee_frac_per_side = (cfg["fees"]["taker_pct"] + cfg["fees"]["slippage_pct"]) / 100
    fees = stake * fee_frac_per_side * 2
    pnl_usd = stake * pnl_pct - fees

    # UPDATE condicional: solo cierra si todavia esta abierto. Si en el
    # micro-tiempo entre el SELECT inicial y este UPDATE el bot (exit_loop)
    # ya lo cerro por SL/TP/time, RETURNING id devuelve None y abortamos sin
    # llamar a record_trade_close (que duplicaria el PnL en el cash del
    # portfolio).
    updated = await db.fetch_one(
        """UPDATE trades SET exit_time=%s, exit_price=%s, pnl_usd=%s, pnl_pct=%s,
           fees_usd=%s, exit_reason='manual'
           WHERE id=%s AND exit_time IS NULL
           RETURNING id""",
        (now, price, pnl_usd, pnl_pct * 100, fees, row["id"]),
    )
    if not updated:
        print(
            f"El bot cerro {symbol} antes que el comando manual. No se hace nada. "
            "Verificar el ultimo trade cerrado en `manual_trade.py status` o en Grafana."
        )
        return

    await portfolio.record_trade_close(stake, pnl_usd)
    sign = "+" if pnl_usd >= 0 else ""
    print(f"Trade cerrado: PnL {sign}${pnl_usd:.2f} ({sign}{pnl_pct*100:.2f}%)")


async def cmd_status(args, cfg, executor, portfolio):
    equity = await portfolio.get_equity(executor)
    print("=== ESTADO ACTUAL ===")
    print(f"Equity: ${equity:.2f} | Cash: ${portfolio.cash:.2f}")

    open_trades = await db.fetch_all(
        "SELECT symbol, side, entry_price, entry_price*quantity as stake, stop_loss, take_profit, entry_time FROM trades WHERE exit_time IS NULL ORDER BY entry_time"
    )
    print(f"\nPosiciones abiertas: {len(open_trades)}")
    for t in open_trades:
        price = await executor.get_current_price(t["symbol"])
        entry = float(t["entry_price"])
        if price:
            pnl_pct = (price - entry) / entry if t["side"] == "LONG" else (entry - price) / entry
            print(f"  {t['side']} {t['symbol']} | Entry: {entry:.4f} | Now: {price:.4f} | PnL: {pnl_pct*100:+.2f}%")
        else:
            print(f"  {t['side']} {t['symbol']} | Entry: {entry:.4f} | Price: N/A")

    frozen = await db.fetch_all("SELECT symbol, consecutive_sl, frozen_at, status FROM frozen_pairs WHERE status='frozen'")
    print(f"\nPares freezeados: {len(frozen)}")
    for f in frozen:
        print(f"  {f['symbol']} — {f['consecutive_sl']} SL consec. desde {f['frozen_at']}")

    cb = await db.fetch_one("SELECT active_until, reason FROM circuit_breaker_state ORDER BY id DESC LIMIT 1")
    if cb:
        print(f"\nCircuit breaker activo hasta: {cb['active_until']} ({cb['reason']})")
    else:
        print("\nCircuit breaker: inactivo")


async def cmd_unfreeze(args, cfg, executor, portfolio):
    symbol = args.symbol
    row = await db.fetch_one(
        "SELECT id FROM frozen_pairs WHERE symbol = %s AND status = 'frozen'",
        (symbol,),
    )
    if not row:
        print(f"{symbol} no está freezeado actualmente")
        return

    import datetime
    await db.execute(
        "UPDATE frozen_pairs SET status='released', unfrozen_at=%s, unfreeze_reason='Manual release' WHERE id=%s",
        (datetime.datetime.now(datetime.UTC), row["id"]),
    )
    print(f"{symbol} descongelado manualmente. El bot puede volver a operar con él.")


async def main():
    parser = argparse.ArgumentParser(description="Manual Trade Tool — Alpha Bot")
    subparsers = parser.add_subparsers(dest="command")

    p_open = subparsers.add_parser("open", help="Abrir posición manual")
    p_open.add_argument("symbol", help="Ej: RUNE/USDT:USDT")
    p_open.add_argument("direction", help="LONG o SHORT")
    p_open.add_argument("stake", type=float, help="Stake en USD")
    p_open.add_argument("--sl", type=float, help="Stop loss % (default: config)")
    p_open.add_argument("--tp", type=float, help="Take profit % (default: config)")

    p_close = subparsers.add_parser("close", help="Cerrar posición abierta")
    p_close.add_argument("symbol", help="Ej: RUNE/USDT:USDT")

    subparsers.add_parser("status", help="Ver estado actual")

    p_unfreeze = subparsers.add_parser("unfreeze", help="Descongelar par manualmente")
    p_unfreeze.add_argument("symbol", help="Ej: ARIA/USDT:USDT")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    cfg = load_config()
    await db.init_pool(cfg)

    executor = Executor(cfg, notifier=None)
    await executor.init()

    portfolio = Portfolio(
        initial_balance=cfg["paper_trading"]["initial_balance"],
        is_paper=cfg["paper_trading"]["enabled"],
    )
    await portfolio.init()

    try:
        if args.command == "open":
            await cmd_open(args, cfg, executor, portfolio)
        elif args.command == "close":
            await cmd_close(args, cfg, executor, portfolio)
        elif args.command == "status":
            await cmd_status(args, cfg, executor, portfolio)
        elif args.command == "unfreeze":
            await cmd_unfreeze(args, cfg, executor, portfolio)
    finally:
        await executor.close()
        await db.close_pool()


if __name__ == "__main__":
    asyncio.run(main())
