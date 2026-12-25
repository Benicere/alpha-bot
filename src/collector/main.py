"""
Data Collection Orchestrator.

Runs continuously, collecting:
- Funding rates: every 8h (on schedule) + latest every hour
- Open interest: every 5 minutes
- Candles (1h): every hour

Las liquidaciones (WebSocket) se sacaron el 19/11/2026: no guardaban nada
desde el 15/04 y ninguna estrategia las usaba (ROADMAP, Hecho 19/11/2026).

Usage:
    python -m src.collector.main              # Normal run
    python -m src.collector.main --backfill   # Backfill historical data first
"""

import argparse
import asyncio
import logging
import signal

from src.utils.compat import patch_event_loop

import ccxt.async_support as ccxt

from src import db
from src.config import load_config
from src.utils.logging import setup_logging
from src.collector.pairs import get_whitelist_pairs, update_monitored_pairs
from src.collector.funding import backfill_funding, collect_latest_funding
from src.collector.open_interest import collect_current_oi, backfill_oi
from src.collector.candles import backfill_candles, collect_latest_candles

log = logging.getLogger("alpha_bot.collector")


async def run_collector(cfg: dict, do_backfill: bool = False, standalone: bool = True,
                        catalogo_de=None):
    """
    `catalogo_de`: otra conexión ccxt a Binance que ya vive en el mismo proceso.
    Si se pasa, el collector usa su catálogo de mercados en vez de bajar otro.
    El catálogo es el mismo para spot y futuros (4.726 mercados) y cada copia
    ocupa ~112 MB: tenerlo dos veces era la mitad de la RAM del bot (medido en
    el VPS el 18/11/2026). Las llamadas siguen siendo las de futuros: el tipo de
    mercado sale del símbolo (`BTC/USDT:USDT`), no del catálogo.
    """
    stop_event = asyncio.Event()

    # Handle shutdown gracefully — SOLO si el collector es el proceso principal.
    #
    # `add_signal_handler` REEMPLAZA al handler anterior. Cuando el collector
    # corre embebido dentro de un bot (standalone=False), se lanza DESPUES de
    # que el entry point instalo el suyo, asi que se lo pisaba: SIGTERM apagaba
    # el collector y dejaba al bot esperando, y systemd terminaba matandolo a
    # SIGKILL 90 segundos despues. Quien maneja las senales es el dueno del
    # proceso, no una task adentro. (Detectado el 07/08/2026 midiendo cuanto
    # tardaba un `systemctl restart`.)
    if standalone:
        def _signal_handler():
            log.info("Shutdown signal received")
            stop_event.set()

        try:
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, _signal_handler)
        except NotImplementedError:
            # Windows doesn't support add_signal_handler
            pass

    # Initialize DB pool (skip if already initialized by parent)
    if db._pool is None:
        await db.init_pool(cfg)

    # Use whitelist as the only source of truth for what to collect
    pairs = get_whitelist_pairs(cfg)
    await update_monitored_pairs(pairs, db)
    log.info("Monitoring %d whitelist pairs: %s", len(pairs), pairs)

    # Config shortcut: las funciones del collector necesitan intervalos y
    # timeframe del config. Sin esto, NameError silencioso mata todos los
    # loops menos funding_loop (que fue arrancado antes del error). El bot
    # opera 42 dias asi sin que nadie lo note. Esta linea es load-bearing.
    data_cfg = cfg["data"]

    # Shared exchange instance for REST calls
    exchange = ccxt.binance({"options": {"defaultType": "future"}})

    try:
        # El catálogo se carga ADENTRO del try (revisión 01/12/2026): si Binance no
        # contesta, el error queda en el log con su traza y la conexión se cierra.
        # Afuera, el collector moría sin dejar rastro (es una tarea que nadie espera).
        if catalogo_de is not None:
            # Si el otro todavía no lo bajó, lo baja ahora (una sola vez: ccxt
            # comparte la descarga en curso).
            await catalogo_de.load_markets()
            exchange.set_markets_from_exchange(catalogo_de)
        else:
            await exchange.load_markets()

        # Backfill if requested
        if do_backfill:
            log.info("=== Starting historical backfill ===")
            await backfill_funding(pairs, days=data_cfg["funding_backfill_days"], exchange=exchange)
            await backfill_oi(pairs, days=30)
            await backfill_candles(pairs, timeframe=data_cfg["candle_timeframe"], days=data_cfg["funding_backfill_days"], exchange=exchange)
            log.info("=== Backfill complete ===")

        # Launch concurrent tasks
        tasks = [
            asyncio.create_task(
                _funding_loop(pairs, exchange, stop_event),
                name="funding_loop",
            ),
            asyncio.create_task(
                _oi_loop(pairs, data_cfg["oi_interval_seconds"], stop_event),
                name="oi_loop",
            ),
            asyncio.create_task(
                _candle_loop(pairs, data_cfg["candle_timeframe"], exchange, stop_event),
                name="candle_loop",
            ),
            asyncio.create_task(
                _pair_refresh_loop(cfg, pairs, stop_event),
                name="pair_refresh",
            ),
        ]

        log.info("All collectors running. Press Ctrl+C to stop.")

        # Wait for stop signal or any task failure
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
        for task in done:
            if task.exception():
                log.error("Task %s failed: %s", task.get_name(), task.exception())

        stop_event.set()
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    except Exception as e:
        # Si el setup del collector revienta (ej. NameError al construir tasks),
        # antes esto se tragaba en silencio y solo morian algunos sub-loops sin
        # que nadie se enterara. Ahora gritamos con stack trace completo.
        log.error("Collector setup/run crashed: %s", e, exc_info=True)
        raise
    finally:
        await exchange.close()
        if standalone:
            await db.close_pool()
        log.info("Collector shut down cleanly")


async def _funding_loop(pairs: list[str], exchange, stop_event: asyncio.Event):
    """Collect funding rates every hour."""
    while not stop_event.is_set():
        try:
            await collect_latest_funding(pairs, exchange=exchange)
            log.debug("Funding rates updated for %d pairs", len(pairs))
        except Exception as e:
            log.error("Funding collection error: %s", e)
        await _sleep_or_stop(3600, stop_event)  # 1 hour


async def _oi_loop(pairs: list[str], interval: int, stop_event: asyncio.Event):
    """Collect open interest snapshots at configured interval."""
    while not stop_event.is_set():
        try:
            await collect_current_oi(pairs)
            log.debug("OI snapshots collected for %d pairs", len(pairs))
        except Exception as e:
            log.error("OI collection error: %s", e)
        await _sleep_or_stop(interval, stop_event)


async def _candle_loop(
    pairs: list[str], timeframe: str, exchange, stop_event: asyncio.Event
):
    """Collect latest candles every hour."""
    while not stop_event.is_set():
        try:
            await collect_latest_candles(pairs, timeframe=timeframe, exchange=exchange)
            log.debug("Candles updated for %d pairs", len(pairs))
        except Exception as e:
            log.error("Candle collection error: %s", e)
        await _sleep_or_stop(3600, stop_event)


async def _pair_refresh_loop(cfg: dict, pairs: list[str], stop_event: asyncio.Event):
    """Reload whitelist from config every 24 hours (picks up manual edits).

    Dos detalles que hacian de este loop un no-op hasta el 10/06/2026:
    1. src.pairs cachea el YAML con lru_cache — sin pair_registry.reload()
       este loop releia la misma lista cacheada para siempre.
    2. Los loops de funding/OI/candles capturaron la lista `pairs` al arrancar.
       Por eso mutamos la MISMA lista in place (pairs[:] = ...) en vez de crear
       una nueva: los loops la consultan en cada ciclo y ven el cambio.
    """
    from src import pairs as pair_registry

    while not stop_event.is_set():
        await _sleep_or_stop(86400, stop_event)  # 24 hours
        if stop_event.is_set():
            break
        try:
            pair_registry.reload()
            new_pairs = get_whitelist_pairs(cfg)
            if new_pairs != pairs:
                log.info("Whitelist cambio: %s -> %s", pairs, new_pairs)
            pairs[:] = new_pairs
            await update_monitored_pairs(pairs, db)
            log.info("Pair list refreshed from whitelist: %d pairs", len(pairs))
        except Exception as e:
            log.error("Pair refresh error: %s", e)


async def _sleep_or_stop(seconds: float, stop_event: asyncio.Event):
    """Sleep for duration or until stop event is set."""
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=seconds)
    except TimeoutError:
        pass


def main():
    parser = argparse.ArgumentParser(description="Alpha Bot Data Collector")
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Backfill historical data before starting live collection",
    )
    args = parser.parse_args()

    patch_event_loop()

    cfg = load_config()
    setup_logging(
        level=cfg.get("logging", {}).get("level", "INFO"),
        log_file=cfg.get("logging", {}).get("file"),
    )

    asyncio.run(run_collector(cfg, do_backfill=args.backfill))


if __name__ == "__main__":
    main()
