"""
Trader DeepSeek — el reloj.

Despierta cada 15 minutos y hace, en este orden:
  1. la decisión del día, si a alguien le toca (ciclo.py decide si toca)
  2. las órdenes pendientes que ya se pueden ejecutar (cripto, o ETFs tras la apertura)
  3. el margen de la cartera 6, por si el vigía (vigia.py) estuvo ciego
  4. una vez por hora: los intereses de la 6, snapshots de las carteras ya
     arrancadas y la resolución de las predicciones vencidas

Cada 15 minutos y no cada hora para que la clave, cuando se cargue, se note
enseguida, y para que las órdenes de ETFs salgan cerca de la apertura. Nada de
esto llama a DeepSeek salvo la decisión, así que despertar seguido no cuesta.

Cada paso va en su propio try: que Yahoo no conteste no puede impedir que se
tome el snapshot, ni un snapshot fallido frenar la decisión.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from src import db
from src.llm_trader import ciclo, core, ejecucion, vigia
from src.utils import metricas

log = logging.getLogger("alpha_bot.llm_trader.loop")

INTERVALO = 900


async def tomar_snapshots(mercado, carteras: dict) -> bool:
    """
    Una foto de cada cartera. Solo si están TODOS los precios.

    Distinto del trend, que registraba con los precios que hubiera: acá hay cinco
    ETFs de Yahoo, y un snapshot sin uno de ellos dibujaría una caída de 14% que
    no existió —en un tablero que compara carteras, eso es mentirle al ojo—. Un
    hueco de una hora en el gráfico es mejor que un pozo falso.
    """
    precios = await mercado.precios()
    faltan = core.faltantes(precios)
    if faltan:
        log.warning("Snapshot salteado: falta el precio de %s", faltan)
        return False
    for c in await ciclo.arrancadas(carteras):
        # El interés antes de la foto, para que la foto lo incluya (solo la 6 paga).
        async with c.candado:
            await c.cobrar_intereses(precios, datetime.now(UTC))
        await c.snapshot(precios)
    return True


async def resolver_predicciones(mercado, ahora: datetime) -> int:
    """
    Cierra las predicciones cuyo plazo ya pasó:
    - cripto: el precio 24 horas después de la decisión (se toma en la primera
      vuelta horaria posterior; un desfase de minutos no sesga hacia ningún lado);
    - ETFs: el cierre de la sesión siguiente, una vez terminada.
    """
    filas = await db.fetch_all(
        "SELECT id, activo, precio_ref, sesion_ref, vence FROM llm_predicciones "
        "WHERE resuelta_at IS NULL")
    if not filas:
        return 0
    cripto = [f for f in filas if f["vence"] is not None and f["vence"] <= ahora]
    # Solo se le pregunta a Yahoo por las que ya PUEDEN tener su cierre: si desde la
    # sesión de referencia no terminó ninguna otra, no hay nada que buscar.
    ultimo = core.ultimo_cierre_posible(ahora)
    etf = [f for f in filas if f["sesion_ref"] is not None and f["sesion_ref"] < ultimo]
    precios = await mercado.precios(sorted({f["activo"] for f in cripto})) if cripto else {}
    barras = {c: await mercado.barras(c, dias=10) for c in sorted({f["activo"] for f in etf})}

    n = 0
    for f in cripto:
        if f["activo"] in precios:
            await _resolver(f["id"], float(f["precio_ref"]), precios[f["activo"]], ahora)
            n += 1
    for f in etf:
        b = core.sesion_siguiente_cerrada(barras.get(f["activo"], []), f["sesion_ref"], ahora)
        if b is not None and b.cierre is not None:
            await _resolver(f["id"], float(f["precio_ref"]), b.cierre, ahora)
            n += 1
    return n


async def _resolver(pid: int, ref: float, final: float, ahora: datetime) -> None:
    await db.execute(
        "UPDATE llm_predicciones SET precio_final = %s, subio = %s, resuelta_at = %s "
        "WHERE id = %s", (final, final > ref, ahora, pid))


async def run_llm_loop(cfg: dict, mercado, cerebro, carteras: dict, notifier,
                       stop_event: asyncio.Event, vigias: dict | None = None) -> None:
    vigias = vigias or {}
    ultima_hora = None
    while not stop_event.is_set():
        ahora = datetime.now(UTC)
        try:
            await ciclo.ciclo_diario(cfg, mercado, cerebro, carteras, notifier, ahora)
        except Exception as e:
            log.error("Ciclo de decisión falló: %s", e, exc_info=True)

        try:
            if await ejecucion.hay_ejecutables(ahora):
                await ejecucion.ejecutar_pendientes(mercado, carteras, ahora)
        except Exception as e:
            log.error("Ejecución de pendientes falló: %s", e, exc_info=True)

        try:
            await vigia.revisar_margen(mercado, carteras, vigias, notifier, ahora)
        except Exception as e:
            log.error("Revisión del margen falló: %s", e, exc_info=True)

        hora = ahora.replace(minute=0, second=0, microsecond=0)
        if hora != ultima_hora:
            ultima_hora = hora
            try:
                if await ciclo.inicio_del_experimento() is not None:
                    await tomar_snapshots(mercado, carteras)
                    await resolver_predicciones(mercado, ahora)
            except Exception as e:
                log.error("Snapshot o predicciones fallaron: %s", e, exc_info=True)
            # SLO-3: la memoria, una vez por hora como en el trend.
            rss = metricas.memoria_rss_mb()
            if rss is not None:
                await metricas.registrar(metricas.MEMORIA_RSS_MB, rss)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=INTERVALO)
        except TimeoutError:
            pass
