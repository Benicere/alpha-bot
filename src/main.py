"""
Alpha Bot — Entry point.

Orquesta el bootstrap del bot: levanta DB, Telegram, executor, risk, portfolio,
ML scorer, y arranca los dos loops concurrentes (signal + exit). Cuando uno de
los dos termina (por excepcion o stop_event), apaga todo limpiamente.

La logica de cada loop vive en src/loops/. La logica de shutdown via archivo
STOP vive en src/shutdown.py. Este archivo solo orquesta — debe quedarse chico.

Usage:
    .venv/Scripts/python.exe -m src.main                 # Run bot
    .venv/Scripts/python.exe -m src.main --backfill      # Backfill data first
    .venv/Scripts/python.exe -m src.main --dry-check     # Generate signals without trading
"""

# Patch del event loop para Windows — debe ir antes de cualquier import async.
from src.utils.compat import patch_event_loop
patch_event_loop()

import argparse
import asyncio
import logging
import os

from src import db
from src.config import load_config
from src.utils.logging import setup_logging
from src.ml.scorer import SignalScorer
from src.execution.executor import Executor
from src.execution.risk import RiskManager
from src.execution.portfolio import Portfolio
from src.collector.main import run_collector
from src.utils.telegram import TelegramNotifier
from src.loops.signal_loop import run_signal_loop, signal_cycle
from src.loops.exit_loop import run_exit_loop
from src.shutdown import clear_stop_file
from src.sensors import MacroDetector, BtcRegimeWatcher, MacroCalendar

log = logging.getLogger("alpha_bot.main")


async def run_bot(cfg: dict, backfill: bool = False, dry_check: bool = False):
    """Bootstrap completo + arranque de los dos loops."""
    stop_event = asyncio.Event()

    await db.init_pool(cfg)
    notifier = await _init_telegram(cfg)

    executor = Executor(cfg, notifier=notifier)
    await executor.init()

    risk_mgr = RiskManager(cfg)
    await risk_mgr.init()

    portfolio = Portfolio(
        initial_balance=cfg["paper_trading"]["initial_balance"],
        is_paper=cfg["paper_trading"]["enabled"],
    )
    await portfolio.init()

    # ML opcional. Si no hay modelo entrenado, las senales pasan sin filtro.
    scorer = SignalScorer(threshold=cfg.get("ml", {}).get("score_threshold", 0.55))
    ml_enabled = cfg.get("ml", {}).get("enabled", False)
    if ml_enabled:
        if scorer.load():
            log.info("ML scorer loaded (threshold=%.2f)", scorer.threshold)
        else:
            log.warning("ML enabled but no model found — signals pass through unfiltered")

    signal_cfg = cfg["signals"]
    cached_signals: list[dict] = []  # estado compartido entre signal_loop y exit_loop

    # Sensores de contexto de mercado (NO actuadores, solo alertas informativas).
    sensors = {
        "macro": MacroDetector(notifier=notifier),
        "btc_regime": BtcRegimeWatcher(notifier=notifier),
        "macro_calendar": MacroCalendar(notifier=notifier),
    }

    collector_task = None
    try:
        if not dry_check:
            # Collector corre como tarea asyncio aparte, no como proceso. Esto es
            # historico — funciona bien y no vale la pena cambiarlo.
            collector_task = asyncio.create_task(
                run_collector(cfg, do_backfill=backfill, standalone=False),
                name="collector",
            )
            await asyncio.sleep(5)  # darle al collector tiempo de inicializar

        log.info("=" * 50)
        log.info(
            "Alpha Bot started — %s mode",
            "PAPER" if cfg["paper_trading"]["enabled"] else "LIVE",
        )
        log.info("=" * 50)

        if dry_check:
            # Modo de chequeo manual: corre 1 ciclo de senales, no trading.
            await signal_cycle(
                cfg, signal_cfg, executor, risk_mgr, portfolio,
                scorer, ml_enabled, cached_signals, notifier,
                sensors=sensors, dry_check=True,
            )
        else:
            await _run_loops(
                cfg, signal_cfg, executor, risk_mgr, portfolio,
                scorer, ml_enabled, cached_signals, notifier, stop_event,
                sensors=sensors,
            )

    except KeyboardInterrupt:
        log.info("Shutdown requested via KeyboardInterrupt")
    finally:
        clear_stop_file()
        if collector_task and not collector_task.done():
            collector_task.cancel()
            try:
                await collector_task
            except asyncio.CancelledError:
                # Cancelacion esperada — el bot esta cerrando.
                pass
            except Exception as e:
                # Cualquier OTRA excepcion del collector durante shutdown se
                # loguea. Lecciones del collector zombie: errores silenciados
                # son bombas de tiempo.
                log.warning("collector_task exited with: %s", e, exc_info=True)
        if notifier:
            await notifier.close()
        await executor.close()
        await db.close_pool()
        log.info("Alpha Bot shut down cleanly")


async def _init_telegram(cfg: dict):
    """Devuelve TelegramNotifier listo, o None si esta deshabilitado/mal configurado."""
    tg_cfg = cfg.get("telegram", {})
    if not tg_cfg.get("enabled", False):
        return None
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN") or tg_cfg.get("bot_token", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID") or tg_cfg.get("chat_id", "")
    if not bot_token or not chat_id:
        log.warning("Telegram enabled but bot_token or chat_id missing")
        return None
    notifier = TelegramNotifier(bot_token, chat_id)
    await notifier.init()
    return notifier


async def _run_loops(
    cfg, signal_cfg, executor, risk_mgr, portfolio,
    scorer, ml_enabled, cached_signals, notifier, stop_event,
    sensors=None,
):
    """Arranca los dos loops y espera. Si uno falla, cancela el otro."""
    signal_task = asyncio.create_task(
        run_signal_loop(
            cfg, signal_cfg, executor, risk_mgr, portfolio,
            scorer, ml_enabled, cached_signals, notifier, stop_event,
            sensors=sensors,
        ),
        name="signal_loop",
    )
    exit_task = asyncio.create_task(
        run_exit_loop(
            cfg, signal_cfg, executor, risk_mgr, portfolio,
            cached_signals, notifier, stop_event,
        ),
        name="exit_loop",
    )

    done, pending = await asyncio.wait(
        [signal_task, exit_task],
        return_when=asyncio.FIRST_EXCEPTION,
    )
    failed_exc: BaseException | None = None
    for task in done:
        if task.exception():
            if failed_exc is None:
                failed_exc = task.exception()
            log.error(
                "Task %s failed: %s", task.get_name(), task.exception(),
                exc_info=task.exception(),
            )

    stop_event.set()
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)

    # Re-raise: si un loop crasheo, el proceso tiene que terminar con exit
    # code != 0 para que systemd (Restart=on-failure) lo reinicie. Hasta el
    # 10/06/2026 esto retornaba normal -> run_bot hacia su cleanup -> el
    # proceso salia con exit 0 -> systemd lo daba por terminado OK y el bot
    # quedaba muerto hasta que alguien lo notara (a lo sumo, el healthcheck
    # horario avisaba por Telegram, pero nada lo levantaba solo).
    if failed_exc is not None:
        raise failed_exc


def main():
    parser = argparse.ArgumentParser(description="Alpha Bot Trading System")
    parser.add_argument(
        "--backfill", action="store_true",
        help="Backfill historical data before starting",
    )
    parser.add_argument(
        "--dry-check", action="store_true",
        help="Generate signals only, don't trade",
    )
    args = parser.parse_args()

    cfg = load_config()
    log_cfg = cfg.get("logging", {})
    setup_logging(
        level=log_cfg.get("level", "INFO"),
        log_file=log_cfg.get("file"),
        fmt=log_cfg.get("format", "text"),
    )

    # Selector de estrategia por config. El servicio systemd del VPS llama
    # `python -m src.main` (no se puede cambiar sin root); para correr otra
    # estrategia alcanza con activarla en user.yaml. No es magia escondida:
    # queda logueado cuál arranca, y cada una vive en su propio módulo
    # (src/loops funding, src/carry carry, src/trend trend).
    #
    # Solo puede haber UNA activa: si hubiera dos, dos estrategias operarían el
    # mismo capital sin saber una de la otra. Se aborta en vez de elegir por
    # orden de los if.
    activas = [n for n in ("llm_trader", "trend", "carry")
               if cfg.get(n, {}).get("enabled", False)]
    if len(activas) > 1:
        raise SystemExit(
            f"Hay {len(activas)} estrategias activas a la vez en user.yaml: "
            f"{activas}. Dejá una sola en enabled: true.")

    if cfg.get("llm_trader", {}).get("enabled", False):
        log.info("llm_trader.enabled=true → arrancando el TRADER DEEPSEEK (src/llm_main)")
        from src.llm_main import run as run_llm
        asyncio.run(run_llm(cfg, backfill=args.backfill))
        return

    if cfg.get("trend", {}).get("enabled", False):
        log.info("trend.enabled=true → arrancando estrategia TREND (src/trend_main)")
        from src.trend_main import run as run_trend
        asyncio.run(run_trend(cfg, backfill=args.backfill))
        return

    if cfg.get("carry", {}).get("enabled", False):
        log.info("carry.enabled=true → arrancando estrategia CARRY (src/carry_main)")
        from src.carry_main import run as run_carry
        asyncio.run(run_carry(cfg, backfill=args.backfill))
        return

    asyncio.run(run_bot(cfg, backfill=args.backfill, dry_check=args.dry_check))


if __name__ == "__main__":
    main()
