"""
Trader DeepSeek — el vigía del margen de la cartera 6 (I/O: red y base).

La 6 puede estar expuesta hasta 3 veces su capital, y una cuenta así se liquida
cuando el capital cae debajo del 25% de lo expuesto (EXP-06). Eso puede pasar
en minutos: el loop de 15 minutos llegaría tarde, y en una liquidación real el
broker no espera. Por eso el vigía mira el precio todo el tiempo:

- Cripto: el WebSocket público de Binance (un precio por segundo de BTC y ETH).
  No usa la API de órdenes ni ninguna clave, y no le pregunta nada a DeepSeek:
  DeepSeek decide una vez por día y nada de esto le cuesta un centavo.
- ETFs: Yahoo, los cinco en UN pedido (Mercado.etfs_en_vivo), cada minuto con
  Wall Street abierto y la cartera con algún ETF; si no, se despierta para la
  apertura, que puede venir con un salto.

El margen se calcula en memoria con cada precio que llega. La base se toca solo
si hay que liquidar. Si el WebSocket se cae, reconecta solo, y mientras tanto el
loop de 15 minutos revisa lo mismo con los precios de siempre (revisar_margen):
el vigía es el camino rápido, no el único.

Una liquidación es una fila más de `llm_decisiones` (estado 'liquidacion'):
cierra al precio de ese momento lo que se puede cerrar (cripto siempre; ETFs
solo con la bolsa abierta) y deja el resto como orden pendiente a cero para la
apertura siguiente. La cartera queda en efectivo hasta su próxima decisión. Es
lo que haría un broker; no se modela la multa de liquidación.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from datetime import UTC, datetime

import aiohttp

from src.llm_trader import ciclo, core, ejecucion
from src.llm_trader.mercado import USER_AGENT

log = logging.getLogger("alpha_bot.llm_trader.vigia")

# data-stream.binance.vision es el dominio de Binance solo para datos de
# mercado; si no contesta, se prueba el general. Probados los dos el 16/11/2026.
BINANCE_WS = (
    "wss://data-stream.binance.vision/stream?streams=btcusdt@miniTicker/ethusdt@miniTicker",
    "wss://stream.binance.com:9443/stream?streams=btcusdt@miniTicker/ethusdt@miniTicker",
)
SIMBOLOS_WS = {"BTCUSDT": "BTC", "ETHUSDT": "ETH"}
# Binance manda uno por segundo; un minuto callado es una conexión muerta.
SIN_DATOS_S = 60.0

ETF_ABIERTO_S = 60.0
ETF_CERRADO_S = 1800.0
REPORTE_S = 3600.0


def segundos_hasta_apertura(ahora: datetime) -> float:
    """
    Cuánto dormir con la bolsa cerrada: hasta la apertura de hoy (9:30 de Nueva
    York) si es día hábil y todavía no pasó, y nunca más de media hora. Ignora
    los feriados: ese día pregunta de más, sin consecuencias.
    """
    et = ahora.astimezone(core.NUEVA_YORK)
    apertura = datetime(et.year, et.month, et.day, 9, 30, tzinfo=core.NUEVA_YORK)
    if et.weekday() < 5 and apertura > ahora:
        return min(ETF_CERRADO_S, (apertura - ahora).total_seconds())
    return ETF_CERRADO_S


def cerrables(cartera, abierto: bool) -> list[str]:
    """Lo que se puede cerrar ahora: cripto siempre, ETFs solo con la bolsa abierta."""
    return sorted(a for a in cartera.tenencias
                  if core.POR_CLAVE[a].tipo == "cripto" or abierto)


async def liquidar(cartera, precios: dict[str, float], abierto: bool, ahora: datetime,
                   notifier) -> bool:
    """
    Si el margen está debajo del mínimo y hay algo que cerrar, liquida. Devuelve
    True si hizo algo.

    Todo bajo el candado de la cartera, y el margen se vuelve a mirar adentro:
    entre que el vigía lo vio y que consiguió el candado pudo haber operado otra
    cosa. Si lo único que queda son ETFs con la bolsa cerrada no hace nada: ya
    tienen su orden a cero para la apertura (de la liquidación que cerró la
    cripto) y, si no la tienen, sus precios no se mueven hasta que abra.
    """
    async with cartera.candado:
        m = cartera.margen(precios)
        cierra = cerrables(cartera, abierto)
        if not cierra or not core.hay_que_liquidar(m):
            return False
        en_espera = sorted(a for a in cartera.tenencias if a not in cierra)
        await cartera.cobrar_intereses(precios, ahora)
        resumen = (f"LIQUIDADA: margen {m.nivel:.1%} (mínimo {core.MARGEN_MANTENIMIENTO:.0%}), "
                   f"expuesta {m.apalancamiento:.2f} veces. Cerró {', '.join(cierra)}"
                   + (f"; {', '.join(en_espera)} salen en la apertura." if en_espera else "."))
        did = await ciclo.registrar(cartera.variante, core.dia_de_decision(ahora),
                                    "liquidacion", resumen=resumen, equity=m.equity)
        for a in cierra:
            q = cartera.tenencias.get(a, 0.0)
            await cartera.operar(a, -q * precios[a], precios[a],
                                 f"LIQUIDACIÓN (decisión {did})", ahora, did, precios=precios)
        # Lo que quedaba de la decisión vigente se cancela, y lo que no se pudo
        # cerrar (ETFs con la bolsa cerrada) sale a cero en la apertura.
        await ejecucion.reemplazar_objetivo(cartera.variante, {}, did, ahora)
        eq = cartera.equity(precios)

    log.warning("%s %s | capital $%.2f", cartera.variante, resumen, eq)
    L = [f"🧨 <b>{core.NOMBRES[cartera.variante]}: LIQUIDADA</b>",
         f"Su capital cayó a {m.nivel:.1%} de lo expuesto (el mínimo es "
         f"{core.MARGEN_MANTENIMIENTO:.0%}). Estaba expuesta {m.apalancamiento:.2f} veces.",
         f"Cerré {', '.join(cierra)} al precio de ahora."]
    if en_espera:
        L.append(f"{', '.join(en_espera)} salen en la próxima apertura de Wall Street.")
    L.append(f"Capital: ${eq:,.2f} ({(eq / cartera.inicial - 1) * 100:+.2f}%). Queda en "
             "efectivo hasta su próxima decisión.")
    await ciclo.avisar(notifier, "\n".join(L))
    return True


async def revisar_margen(mercado, carteras: dict, vigias: dict, notifier,
                         ahora: datetime) -> bool:
    """
    La red de seguridad del loop de 15 minutos: lo mismo que hace el vigía, con
    los precios de siempre, pero solo si el vigía está ciego (WebSocket o Yahoo
    caídos). Si está al día, no se pide nada: ya lo está mirando él.
    """
    hizo = False
    for v in core.CON_APALANCAMIENTO:
        c = carteras[v]
        vigia = vigias.get(v)
        if not c.tenencias or (vigia is not None and vigia.al_dia()):
            continue
        precios = await mercado.precios()
        if core.faltantes(precios):
            log.warning("Margen de %s sin revisar: falta el precio de %s",
                        v, core.faltantes(precios))
            continue
        if core.hay_que_liquidar(c.margen(precios)):
            hizo |= await liquidar(c, precios, await mercado.wall_street_abierto(),
                                   ahora, notifier)
    return hizo


class Vigia:
    """Precios en vivo y margen de una cartera apalancada."""

    def __init__(self, cartera, mercado, notifier) -> None:
        self.cartera = cartera
        self.mercado = mercado
        self.notifier = notifier
        self.precios: dict[str, float] = {}
        self.abierto = False
        self._ult_cripto = 0.0       # monotonic del último precio de Binance
        self._ult_etf = 0.0          # monotonic de la última lectura de Yahoo
        self._peor_nivel = math.inf
        self._mensajes = 0
        self._desde = time.monotonic()

    def al_dia(self) -> bool:
        """¿Tiene precios frescos de lo que la cartera tiene? Si no, mira el loop."""
        ahora = time.monotonic()
        tiene = {core.POR_CLAVE[a].tipo for a in self.cartera.tenencias}
        if "cripto" in tiene and ahora - self._ult_cripto > SIN_DATOS_S:
            return False
        return "etf" not in tiene or ahora - self._ult_etf <= 2 * ETF_CERRADO_S

    async def correr(self, stop_event: asyncio.Event) -> None:
        # Una sesión propia para el WebSocket: la de Mercado tiene un tope de 30 s
        # por pedido, y una conexión que dura horas no puede tenerlo.
        async with aiohttp.ClientSession(headers={"User-Agent": USER_AGENT}) as http:
            tareas = [asyncio.create_task(self._cripto(http, stop_event), name="vigia_cripto"),
                      asyncio.create_task(self._etfs(stop_event), name="vigia_etfs")]
            log.info("Vigía del margen de %s en marcha (x%g máximo, liquida debajo de %.0f%%)",
                     self.cartera.variante, core.tope_de(self.cartera.variante),
                     core.MARGEN_MANTENIMIENTO * 100)
            try:
                await stop_event.wait()
            finally:
                for t in tareas:
                    t.cancel()
                await asyncio.gather(*tareas, return_exceptions=True)

    @staticmethod
    async def _pausa(stop_event: asyncio.Event, segundos: float) -> None:
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=segundos)
        except TimeoutError:
            pass

    def _tiene(self, tipo: str) -> bool:
        return any(core.POR_CLAVE[a].tipo == tipo for a in self.cartera.tenencias)

    async def _cripto(self, http: aiohttp.ClientSession, stop_event: asyncio.Event) -> None:
        espera, intento = 1.0, 0
        while not stop_event.is_set():
            url = BINANCE_WS[intento % len(BINANCE_WS)]
            try:
                async with http.ws_connect(url, heartbeat=30) as ws:
                    log.info("Vigía: conectado a %s", url.split("/stream")[0])
                    espera = 1.0
                    while not stop_event.is_set():
                        msg = await ws.receive(timeout=SIN_DATOS_S)
                        if msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING,
                                        aiohttp.WSMsgType.ERROR):
                            raise ConnectionError(f"Binance cerró el WebSocket ({msg.type.name})")
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        d = (json.loads(msg.data) or {}).get("data") or {}
                        clave = SIMBOLOS_WS.get(str(d.get("s")))
                        px = float(d.get("c") or 0)
                        if clave and px > 0:
                            self.precios[clave] = px
                            self._ult_cripto = time.monotonic()
                            self._mensajes += 1
                            # Sin cripto en la cartera, su precio no mueve el margen.
                            if self._tiene("cripto"):
                                await self.revisar()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                intento += 1
                log.warning("Vigía: el WebSocket de Binance cayó (%s: %s); reconecto en %.0fs",
                            type(e).__name__, e, espera)
            await self._pausa(stop_event, espera)
            espera = min(espera * 2, 60.0)

    async def _etfs(self, stop_event: asyncio.Event) -> None:
        fallas = 0
        while not stop_event.is_set():
            try:
                lectura = await self.mercado.etfs_en_vivo()
                if lectura is None:
                    fallas += 1
                else:
                    fallas = 0
                    precios, self.abierto = lectura
                    self.precios.update(precios)
                    self._ult_etf = time.monotonic()
                    await self.revisar()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                fallas += 1
                log.error("Vigía: error leyendo ETFs: %s", e, exc_info=True)
            self._reportar()
            if fallas:
                pausa = min(ETF_ABIERTO_S * 2 ** fallas, ETF_CERRADO_S)
            elif self.abierto and self._tiene("etf"):
                pausa = ETF_ABIERTO_S
            else:
                # Despierta justo después de la apertura: ahí puede venir un salto.
                pausa = segundos_hasta_apertura(datetime.now(UTC)) + 5
            await self._pausa(stop_event, max(pausa, 5.0))

    def _reportar(self) -> None:
        """Una línea por hora en el log: cuántos precios llegaron y el peor margen."""
        if time.monotonic() - self._desde < REPORTE_S:
            return
        peor = "sin exposición" if math.isinf(self._peor_nivel) else f"{self._peor_nivel:.1%}"
        log.info("Vigía: %d precios de cripto en la última hora; peor margen %s",
                 self._mensajes, peor)
        self._peor_nivel, self._mensajes = math.inf, 0
        self._desde = time.monotonic()

    async def revisar(self) -> None:
        """Con cada precio nuevo: ¿hay que liquidar? Nunca levanta."""
        c = self.cartera
        try:
            if not c.tenencias or any(a not in self.precios for a in c.tenencias):
                return
            m = c.margen(self.precios)
            self._peor_nivel = min(self._peor_nivel, m.nivel)
            if (core.hay_que_liquidar(m) and not c.candado.locked()
                    and cerrables(c, self.abierto)):
                await liquidar(c, dict(self.precios), self.abierto,
                               datetime.now(UTC), self.notifier)
        except Exception as e:
            # Un error acá no puede matar la conexión: el próximo precio vuelve a probar.
            log.error("Vigía: error revisando el margen: %s", e, exc_info=True)
