"""
Alpha Bot — Carry delta-neutral. Entry point.

Estrategia alternativa (EXP-03, la única sobreviviente de la campaña de
validación — ver reports/experimentos/ y el .tex sec:tesis-final). Corre el
collector (para mantener funding_rates fresco) + el loop del carry.

Es un proceso SEPARADO del bot de funding (src/main.py): cada estrategia su
entry point, su loop, sus tablas (Mandamiento 1/3). En el VPS corre este, no
aquel.

Usage:
    .venv/Scripts/python.exe -m src.carry_main
    .venv/Scripts/python.exe -m src.carry_main --backfill   # backfill antes
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import logging

from src import db
from src import pairs as pair_registry
from src.config import load_config
from src.utils.logging import setup_logging
from src.collector.main import run_collector
from src.utils.telegram import TelegramNotifier
from src.carry.live import CarryExecutor
from src.carry.portfolio import CarryPortfolio
from src.carry.loop import run_carry_loop
from src.shutdown import clear_stop_file
import os

log = logging.getLogger("alpha_bot.carry_main")


async def run(cfg: dict, backfill: bool = False):
    stop_event = asyncio.Event()
    await db.init_pool(cfg)

    notifier = None
    tg = cfg.get("telegram", {})
    if tg.get("enabled"):
        token = os.environ.get("TELEGRAM_BOT_TOKEN") or tg.get("bot_token", "")
        chat = os.environ.get("TELEGRAM_CHAT_ID") or tg.get("chat_id", "")
        if token and chat:
            notifier = TelegramNotifier(token, chat)
            await notifier.init()

    executor = CarryExecutor(cfg, notifier=notifier)
    await executor.init()

    portfolio = CarryPortfolio(
        initial_balance=cfg["paper_trading"]["initial_balance"],
        is_paper=cfg["paper_trading"]["enabled"],
    )
    await portfolio.init()

    # Universo del carry: la whitelist (pares líquidos, funding fresco). El carry
    # no necesita el universo de 36 del sweep — opera UNO a la vez, el de mejor
    # funding, y la whitelist ya garantiza liquidez en las dos patas (spot+perp).
    symbols = pair_registry.whitelist()

    collector_task = None
    try:
        collector_task = asyncio.create_task(
            run_collector(cfg, do_backfill=backfill, standalone=False),
            name="collector",
        )
        await asyncio.sleep(5)

        log.info("=" * 50)
        log.info("Alpha Bot CARRY started — %s mode | %d pares",
                 "PAPER" if cfg["paper_trading"]["enabled"] else "LIVE", len(symbols))
        log.info("=" * 50)

        await _run(executor, portfolio, notifier, stop_event, symbols, cfg)
    except KeyboardInterrupt:
        log.info("Shutdown via KeyboardInterrupt")
    finally:
        clear_stop_file()
        if collector_task and not collector_task.done():
            collector_task.cancel()
            try:
                await collector_task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                log.warning("collector_task exited with: %s", e, exc_info=True)
        if notifier:
            await notifier.close()
        await executor.close()
        await db.close_pool()
        log.info("Alpha Bot CARRY shut down cleanly")


async def _run(executor, portfolio, notifier, stop_event, symbols, cfg):
    task = asyncio.create_task(
        run_carry_loop(cfg, executor, portfolio, notifier, stop_event, symbols),
        name="carry_loop",
    )
    done, pending = await asyncio.wait([task], return_when=asyncio.FIRST_EXCEPTION)
    failed = None
    for t in done:
        if t.exception():
            failed = t.exception()
            log.error("carry_loop failed: %s", t.exception(), exc_info=t.exception())
    stop_event.set()
    for t in pending:
        t.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    # Exit code != 0 para que systemd reinicie (lección del 10/06).
    if failed is not None:
        raise failed


def main():
    parser = argparse.ArgumentParser(description="Alpha Bot — Carry delta-neutral")
    parser.add_argument("--backfill", action="store_true")
    args = parser.parse_args()
    cfg = load_config()
    log_cfg = cfg.get("logging", {})
    setup_logging(level=log_cfg.get("level", "INFO"),
                  log_file=log_cfg.get("file"), fmt=log_cfg.get("format", "text"))
    asyncio.run(run(cfg, backfill=args.backfill))


if __name__ == "__main__":
    main()
