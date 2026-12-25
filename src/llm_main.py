"""
Alpha Bot — Trader DeepSeek (EXP-04). Entry point.

Un LLM decide una vez por día cuánto tener de siete activos, en seis carteras
de papel que se comparan entre sí (ver src/llm_trader/__init__.py y el
pre-registro en reports/experimentos/04_trader_deepseek.md).

Mismo esqueleto que src/trend_main.py: su propio proceso, su loop y sus tablas
(Mandamientos 1 y 3). Sigue corriendo el collector de BTC y ETH aunque esta
estrategia no lo use: mantiene al día los datos de mercado con los que se
validaron las anteriores, y el healthcheck vigila su frescura.

Arranca aunque NO haya clave de DeepSeek: queda esperando, y la toma sola del
.env en cuanto aparece (cerebro.leer_clave la relee en cada vuelta).

Usage:
    .venv/Scripts/python.exe -m src.llm_main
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
from src.llm_trader import ciclo, core
from src.llm_trader.cerebro import Cerebro, leer_clave
from src.llm_trader.loop import run_llm_loop
from src.llm_trader.mercado import Mercado
from src.llm_trader.portfolio import CarteraLLM
from src.llm_trader.vigia import Vigia
from src.shutdown import clear_stop_file
from src.utils.logging import setup_logging
from src.utils.telegram import TelegramNotifier

log = logging.getLogger("alpha_bot.llm_main")


async def run(cfg: dict, backfill: bool = False):
    # Es un experimento de papel por diseño: no hay broker detrás de los ETFs, y
    # dejar que un LLM mueva plata real no está en discusión sin resultados.
    if not cfg["paper_trading"]["enabled"]:
        raise SystemExit("El trader DeepSeek es solo paper: dejá paper_trading.enabled: true.")

    stop_event = asyncio.Event()
    # Mismo motivo que en trend_main: sin esto systemd mata el proceso a los 90 s.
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

    mercado = Mercado()
    await mercado.init()
    cerebro = Cerebro(cfg.get("deepseek", {}).get("precios", {}))
    await cerebro.init()

    inicial = cfg["paper_trading"]["initial_balance"]
    carteras = {v: CarteraLLM(v, inicial) for v in core.VARIANTES}
    for c in carteras.values():
        await c.init()

    collector_task = None
    try:
        collector_task = asyncio.create_task(
            run_collector(cfg, do_backfill=backfill, standalone=False,
                          catalogo_de=mercado.binance), name="collector")
        await asyncio.sleep(5)

        t0 = await ciclo.inicio_del_experimento()
        hay_clave = leer_clave() is not None
        log.info("=" * 60)
        log.info("Alpha Bot DEEPSEEK started — PAPER | %s | %s",
                 ", ".join(core.CLAVES),
                 f"experimento en curso desde {t0:%d/%m/%Y}" if t0 else
                 ("clave cargada, arranca en esta vuelta" if hay_clave
                  else "esperando DEEPSEEK_API_KEY en el .env"))
        log.info("=" * 60)
        if notifier:
            if t0:
                estado = f"Experimento en curso desde el {t0:%d/%m/%Y}."
            elif hay_clave:
                estado = "La clave ya está cargada: arranca desde las 16:30 de Nueva York."
            else:
                estado = ("Esperando la clave: cuando aparezca DEEPSEEK_API_KEY en el .env, "
                          "arranca solo desde las 16:30 de Nueva York, sin reiniciar nada.")
            await notifier.send_message(
                "🧠 Alpha Bot DEEPSEEK arrancó\n"
                f"Seis carteras de papel de ${inicial:,.0f}: DeepSeek con internet, "
                "DeepSeek solo con precio, comprar y esperar, al azar, DeepSeek con "
                "internet y cortos, y DeepSeek con cortos y apalancamiento.\n"
                f"Activos: {', '.join(core.CLAVES)}\n{estado}")

        # El vigía del margen de la 6: precios en vivo, sin DeepSeek. Si su
        # conexión se cae, el loop revisa el margen cada 15 minutos.
        vigias = {v: Vigia(carteras[v], mercado, notifier) for v in core.CON_APALANCAMIENTO}
        task = asyncio.create_task(
            run_llm_loop(cfg, mercado, cerebro, carteras, notifier, stop_event, vigias),
            name="llm_loop")
        tareas_vigia = [asyncio.create_task(vg.correr(stop_event), name=f"vigia_{v}")
                        for v, vg in vigias.items()]
        done, _ = await asyncio.wait([task, *tareas_vigia],
                                     return_when=asyncio.FIRST_EXCEPTION)
        for t in done:
            exc = t.exception()
            if exc is not None:
                # Exit code != 0 para que systemd reinicie (lección del 10/06).
                log.error("llm_loop failed: %s", exc, exc_info=exc)
                raise exc
    except KeyboardInterrupt:
        log.info("Shutdown via KeyboardInterrupt")
    finally:
        stop_event.set()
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
        await cerebro.close()
        await mercado.close()
        await db.close_pool()
        log.info("Alpha Bot DEEPSEEK shut down cleanly")


def main():
    parser = argparse.ArgumentParser(description="Alpha Bot — Trader DeepSeek")
    parser.add_argument("--backfill", action="store_true")
    args = parser.parse_args()
    cfg = load_config()
    log_cfg = cfg.get("logging", {})
    setup_logging(level=log_cfg.get("level", "INFO"),
                  log_file=log_cfg.get("file"), fmt=log_cfg.get("format", "text"))
    asyncio.run(run(cfg, backfill=args.backfill))


if __name__ == "__main__":
    main()
