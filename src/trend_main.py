"""
Alpha Bot — Trend following con vol targeting. Entry point.

La estrategia que sobrevivió al patio de recreo (ver patio_de_recreo/HALLAZGO.md):
BTC y ETH sobre su media de 200 días -> comprado; abajo -> efectivo; exposición
escalada por volatilidad, sin apalancamiento, en mercado SPOT.

Proceso SEPARADO del bot de funding y del carry: cada estrategia su entry
point, su loop y sus tablas (Mandamiento 1/3). Corre el collector para mantener
`candles` fresco —que es de donde sale la señal— más el loop de trend.

Usage:
    .venv/Scripts/python.exe -m src.trend_main
    .venv/Scripts/python.exe -m src.trend_main --backfill
"""

from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import logging
import os
import signal

from src import db
from src.collector.main import run_collector
from src.config import load_config
from src.shutdown import clear_stop_file
from src.trend import core
from src.trend.live import TrendExecutor
from src.trend.loop import run_trend_loop
from src.trend.portfolio import TrendPortfolio
from src.utils.logging import setup_logging
from src.utils.telegram import TelegramNotifier

log = logging.getLogger("alpha_bot.trend_main")

# Universo FIJO y deliberado: BTC y ETH, nada más.
#
# No es una lista de configuración que alguien pueda "ampliar un poquito". El
# patio de recreo probó explícitamente que agregar activos EMPEORA el resultado
# (Calmar 1.26 con BTC+ETH, 0.65 con 8 grandes, 0.39 con 36 pares), y estos dos
# son además los únicos sin sesgo de supervivencia: no se van a delistar.
# Cambiar esta lista = otra estrategia = hay que re-validarla desde cero.
SYMBOLS = ["BTC/USDT:USDT", "ETH/USDT:USDT"]


async def run(cfg: dict, backfill: bool = False):
    stop_event = asyncio.Event()

    # SIGTERM es como systemd pide que el bot se apague (`systemctl restart`).
    # Sin este handler, Python lo ignora, el loop se queda esperando su próxima
    # vuelta y systemd termina matándolo a SIGKILL después de 90 segundos —
    # justo lo que NO querés que pase en medio de una orden. Con el handler el
    # bot cierra en segundos y libera Binance y la DB como corresponde.
    try:
        loop = asyncio.get_running_loop()
        def _pedir_cierre(s: signal.Signals) -> None:
            log.info("Señal %s recibida: cerrando", s.name)
            stop_event.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _pedir_cierre, sig)
    except NotImplementedError:
        pass   # Windows no soporta add_signal_handler; en el VPS (Linux) sí

    await db.init_pool(cfg)

    notifier = None
    tg = cfg.get("telegram", {})
    if tg.get("enabled"):
        token = os.environ.get("TELEGRAM_BOT_TOKEN") or tg.get("bot_token", "")
        chat = os.environ.get("TELEGRAM_CHAT_ID") or tg.get("chat_id", "")
        if token and chat:
            notifier = TelegramNotifier(token, chat)
            await notifier.init()

    executor = TrendExecutor(cfg, notifier=notifier)
    await executor.init()

    portfolio = TrendPortfolio(
        initial_balance=cfg["paper_trading"]["initial_balance"],
        is_paper=cfg["paper_trading"]["enabled"],
    )
    await portfolio.init()

    # Reconciliar contra el exchange ANTES de operar (F1-A). Solo hace algo en
    # live: en paper no hay posiciones reales contra las cuales comparar.
    #
    # Si el proceso murió entre que una orden se ejecutó en Binance y que se
    # registró en la base, este es el único momento en que se puede notar. No se
    # frena el arranque —el bot igual sirve más andando que apagado— pero queda
    # el grito en el log y en Telegram para que un humano mire.
    descuadrados = await executor.reconciliar_con_el_exchange(portfolio.holdings)
    if descuadrados and notifier:
        try:
            await notifier.send_message(
                "⚠️ DESCUADRE con el exchange en " + ", ".join(descuadrados) +
                "\nLa base y Binance no coinciden. Puede haber una orden "
                "ejecutada que no quedó registrada. Revisar antes de confiar "
                "en el equity.")
        except Exception as e:
            log.warning("No se pudo avisar del descuadre: %s", e)

    collector_task = None
    try:
        collector_task = asyncio.create_task(
            run_collector(cfg, do_backfill=backfill, standalone=False),
            name="collector",
        )
        await asyncio.sleep(5)

        log.info("=" * 60)
        log.info("Alpha Bot TREND started — %s | %s | MA%d + vol target %.0f%%",
                 "PAPER" if cfg["paper_trading"]["enabled"] else "LIVE",
                 ", ".join(s.split("/")[0] for s in SYMBOLS),
                 core.MA_WINDOW, core.VOL_TARGET * 100)
        log.info("=" * 60)

        if notifier:
            await notifier.send_message(
                f"🤖 Alpha Bot TREND arrancó\n"
                f"Estrategia: MA{core.MA_WINDOW} + vol target {core.VOL_TARGET:.0%}\n"
                f"Activos: {', '.join(s.split('/')[0] for s in SYMBOLS)} (spot)\n"
                f"Capital: ${cfg['paper_trading']['initial_balance']:,.2f}")

        await _run(executor, portfolio, notifier, stop_event, SYMBOLS, cfg)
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
        log.info("Alpha Bot TREND shut down cleanly")


async def _run(executor, portfolio, notifier, stop_event, symbols, cfg):
    task = asyncio.create_task(
        run_trend_loop(cfg, executor, portfolio, notifier, stop_event, symbols),
        name="trend_loop",
    )
    done, pending = await asyncio.wait([task], return_when=asyncio.FIRST_EXCEPTION)
    failed = None
    for t in done:
        if t.exception():
            failed = t.exception()
            log.error("trend_loop failed: %s", t.exception(), exc_info=t.exception())
    stop_event.set()
    for t in pending:
        t.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    # Exit code != 0 para que systemd reinicie (lección del 10/06).
    if failed is not None:
        raise failed


def main():
    parser = argparse.ArgumentParser(description="Alpha Bot — Trend following")
    parser.add_argument("--backfill", action="store_true")
    args = parser.parse_args()
    cfg = load_config()
    log_cfg = cfg.get("logging", {})
    setup_logging(level=log_cfg.get("level", "INFO"),
                  log_file=log_cfg.get("file"), fmt=log_cfg.get("format", "text"))
    asyncio.run(run(cfg, backfill=args.backfill))


if __name__ == "__main__":
    main()
