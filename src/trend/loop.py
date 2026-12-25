"""
Trend — loop principal.

Un solo ciclo, una decisión por día. La estrategia mira cierres diarios, así
que decidir más seguido no agrega información: agrega ruido y fees.

El loop despierta cada hora, pero SOLO decide cuando cambió el día UTC (igual
que el backtest, que usa el cierre diario). El resto de las vueltas son para
tomar snapshots y detectar que el proceso sigue vivo.

Por qué esto no necesita un exit loop como la estrategia de funding: no hay
stop loss ni take profit que vigilar. La salida es que la tendencia se dé
vuelta, y eso solo cambia con el cierre del día.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, UTC

from src import db
from src.shutdown import is_graceful_stop_requested
from src.trend import core
from src.utils import metricas

log = logging.getLogger("alpha_bot.trend.loop")

CHECK_INTERVAL = 3600          # 1 hora
HISTORY_DAYS = core.MA_WINDOW + core.VOL_WINDOW + 20   # colchón para la MA y la vol


async def run_trend_loop(cfg, executor, portfolio, notifier, stop_event,
                         symbols: list[str]):
    ultimo_dia = None
    # La decisión del día se recuerda para que los snapshots de las otras 23
    # horas la arrastren. Entre decisiones el estado NO cambia (solo se mueven
    # los precios), así que un snapshot sin ella describiría mal el mismo
    # momento: quedaba con signals/vol_scale en NULL y todo lo que lee "el
    # último snapshot" —el latido semanal de Telegram y el panel "¿Dónde está
    # la plata?"— mostraba un signo de pregunta en vez de BTC, ETH.
    ultima_decision = None
    while not stop_event.is_set():
        try:
            hoy = datetime.now(UTC).date()
            if ultimo_dia != hoy:
                # SLO-1: cuanto tarda decidir. El `medir` no cambia el flujo —
                # si falla registrando, la decision se toma igual (ver
                # src/utils/metricas.py: medir nunca puede romper lo medido).
                async with metricas.medir(metricas.CICLO_DURACION):
                    decision = await trend_cycle(cfg, executor, portfolio,
                                                 notifier, symbols)
                if decision is not None:
                    ultima_decision = decision
                ultimo_dia = hoy
            else:
                # Entre decisiones solo se registra el estado (para el gráfico).
                #
                # Acá el criterio es DISTINTO del de operar, a propósito: para
                # emitir una orden hacen falta todos los precios (ver F1-E en
                # trend_cycle), pero para registrar alcanza con los que haya.
                # Un snapshot que falta es un hueco en el gráfico y en el
                # historial de picos —lo que costó F1-C—; un snapshot con un
                # equity parcial es un dato de menos, no una orden equivocada.
                #
                # Se registra, y se avisa cuando el número está incompleto para
                # que nadie lo lea como si fuera el equity real.
                precios = await executor.get_prices(symbols)
                if precios:
                    incompletos = [s for s in symbols if not precios.get(s)]
                    if incompletos:
                        log.warning("Snapshot con precios incompletos (falta %s): "
                                    "el equity registrado subestima la cartera",
                                    incompletos)
                    await portfolio.snapshot(precios, ultima_decision)
        except Exception as e:
            # Un ciclo fallido (timeout de Binance, DB ocupada) no puede matar
            # la estrategia: se loguea con traza y se reintenta a la hora.
            log.error("Trend cycle error: %s", e, exc_info=True)

        # SLO-3: cuanta RAM usa el proceso. Una toma por vuelta (cada hora): el
        # OOM killer mato al bot 30 veces en 54 dias durante el carry y nadie se
        # enteraba hasta mirar el journal.
        rss = metricas.memoria_rss_mb()
        if rss is not None:
            await metricas.registrar(metricas.MEMORIA_RSS_MB, rss)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=CHECK_INTERVAL)
        except TimeoutError:
            pass


async def trend_cycle(cfg, executor, portfolio, notifier, symbols: list[str]):
    """La decisión del día: mirar, decidir, rebalancear, registrar.

    Devuelve la decisión tomada (o None si el ciclo se salteó), para que el
    loop la arrastre a los snapshots de las horas siguientes.
    """
    hist, fresco = await executor.get_daily_history(symbols, HISTORY_DAYS)
    if not fresco:
        log.error("Se saltea la decisión del día: los datos no están al día")
        return None

    faltantes = [s for s in symbols if len(hist.get(s, [])) < core.MA_WINDOW]
    if faltantes:
        log.warning("Historia insuficiente para %s (%s): el bot no opera hasta tenerla",
                    faltantes, {s: len(hist.get(s, [])) for s in faltantes})

    decision = core.decide(hist)
    for w in decision.warnings:
        log.warning("core: %s", w)

    # Graceful stop (archivo STOP en la raíz): el operador pidió apagar. No se
    # rebalancea nada nuevo, pero TAMPOCO se liquida lo que hay: vender sería
    # una decisión de trading, y el STOP es una decisión operativa. Lo que está
    # comprado se queda como está hasta que el dueño decida.
    if is_graceful_stop_requested():
        log.info("Graceful stop: el trend no rebalancea (mantiene lo que tiene). "
                 "Decisión que NO se ejecuta: %s", decision.reason)
        await portfolio.snapshot(await executor.get_prices(symbols) or {}, decision)
        return decision

    precios = await executor.get_prices(symbols)
    # Hacen falta los precios de TODOS los símbolos, no de alguno (F1-E, medido
    # el 10/09/2026). `get_prices` devuelve un dict y los símbolos que fallan
    # simplemente no entran; antes esto solo cortaba cuando no venía ninguno.
    #
    # Con uno faltando el bot no se equivocaba un poco: se equivocaba al revés.
    # Sobre una cartera de $2.200 (0,01 BTC + 0,5 ETH + $200 en efectivo), con
    # el precio de ETH ausente:
    #     equity     $2.200 -> $700       (el ETH desaparece de la cuenta)
    #     orden BTC    +$600 -> -$150
    #     orden ETH    -$400 -> +$350     (COMPRA más del que ya tiene)
    # porque `current_weights` usa prices.get(s, 0.0) y concluye que no hay ETH
    # en la cartera. El ciclo siguiente lo deshace, pagando los costos dos veces.
    #
    # Es el mismo criterio que MAX_STALENESS_DAYS: si no se puede saber cuánto
    # vale la cartera, no se opera. Esperar a la hora siguiente es gratis;
    # operar a ciegas no.
    faltan = [s for s in symbols if not precios.get(s)]
    if faltan:
        log.error("Sin precio de %s: se saltea el ciclo. No se opera sin saber "
                  "cuánto vale la cartera entera.", faltan)
        return None

    equity = portfolio.equity(precios)
    actuales = portfolio.current_weights(precios)
    ordenes = core.rebalance_orders(actuales, decision.target_weights, equity)

    await db.execute(
        """
        INSERT INTO trend_signals
            (timestamp, signals, target_weights, vol_scale, realized_vol,
             equity, n_orders, reason, is_paper)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (datetime.now(UTC),
         ",".join(f"{s}={'SI' if v else 'NO'}" for s, v in decision.signals.items()),
         ",".join(f"{s}={w:.4f}" for s, w in decision.target_weights.items()),
         decision.vol_scale, decision.realized_vol, equity, len(ordenes),
         decision.reason, portfolio.is_paper),
    )
    log.info("Decisión: %s | equity $%.2f | %d órdenes",
             decision.reason, equity, len(ordenes))

    if not ordenes:
        await portfolio.snapshot(precios, decision)
        return decision

    # Vender primero: libera efectivo antes de comprar (si no, en un cambio de
    # activo el bot querria comprar sin tener con que).
    for symbol in sorted(ordenes, key=lambda s: ordenes[s]):
        usd = ordenes[symbol]
        px = precios.get(symbol)
        if not px:
            log.warning("Sin precio de %s: se saltea su orden", symbol)
            continue
        if usd > 0:
            # El tope no es el efectivo: es el efectivo MENOS la comisión que
            # esa misma orden va a cobrar. Gastar hasta el último peso deja el
            # saldo en negativo por el fee, y en live el exchange la rechaza.
            # El 1.005 es colchón: entre que se calcula la orden y se ejecuta,
            # el precio se mueve. Sin margen, la orden entra justa y el
            # exchange la rechaza por saldo insuficiente.
            tope = portfolio.cash / (1.005 + getattr(executor, "cost_rate", 0.001))
            if usd > tope:
                log.info("Recortando compra de %s: $%.2f -> $%.2f "
                         "(efectivo $%.2f menos comisión)",
                         symbol, usd, tope, portfolio.cash)
                usd = tope
            if usd < 10:
                continue
        fill = await executor.execute_order(symbol, usd, px, decision.reason,
                                            portfolio.is_paper)
        if fill:
            portfolio.apply_fill(fill["symbol"], fill["side"], fill["usd"],
                                 fill["qty"], fill["fee"])

    await portfolio.snapshot(precios, decision)
    return decision
