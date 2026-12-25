"""
Trend — adapter de ejecución (I/O: Binance, DB, logs).

Opera en SPOT, no en perpetuos: la estrategia no necesita apalancamiento ni
funding, y en spot no existe la liquidación. Es la diferencia más importante
respecto de todo lo anterior del proyecto — acá lo peor que puede pasar es que
el activo baje, no que te cierren la posición.

Paper vs live (misma filosofía del resto del proyecto: "paper == live con
precios reales"):
- PAPER (default): precios spot reales de Binance vía ccxt read-only, sin
  colocar órdenes. Los fills se registran al precio de mercado del momento más
  el costo modelado. Reproduce el vivo sin mover un peso.
- LIVE (requiere API keys spot): órdenes de mercado reales. Queda implementado
  detrás de `paper_trading.enabled`, sin activar.

El historial de precios diarios se lee de la tabla `candles` que llena el
collector — la misma fuente que usó el backtest.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime
from typing import Any

import ccxt.async_support as ccxt

from src import db
from src.fees import SLIPPAGE, SPOT_TAKER_FEE
from src.utils import metricas

log = logging.getLogger("alpha_bot.trend.live")


def spot_symbol(perp_symbol: str) -> str:
    """'BTC/USDT:USDT' -> 'BTC/USDT'."""
    return perp_symbol.split(":")[0]


class TrendExecutor:
    # Costo por lado: el fee taker de SPOT, que es el mercado donde opera, más
    # el slippage. El slippage es un supuesto de modelo, no un fee de Binance;
    # se cobra igual en paper para que el numero no sea optimista. Hasta el
    # 02/11/2026 cobraba el fee de FUTUROS (0,05% en vez de 0,10%), herencia de
    # la estrategia de funding: 0,07% por lado en vez de 0,12%.
    COSTO_POR_LADO = SPOT_TAKER_FEE + SLIPPAGE

    def __init__(self, cfg: dict, notifier=None):
        self.cfg = cfg
        self.paper_mode = cfg["paper_trading"]["enabled"]
        self._notifier = notifier
        # Se crea recién en `init()` porque abrir la conexión es async. El tipo
        # dice `Any` en vez de dejarlo inferir `None`: sin esto, cada uso
        # posterior (`load_markets`, `fetch_ticker`, `create_market_order`)
        # aparece como "None no tiene ese atributo" y esos falsos positivos
        # tapan los errores de tipo que sí importan.
        self._spot: Any = None
        self.cost_rate = self.COSTO_POR_LADO

    async def init(self):
        self._spot = ccxt.binance({"options": {"defaultType": "spot"},
                                   "enableRateLimit": True})
        if not self.paper_mode:
            self._spot.apiKey = self.cfg["exchange"]["api_key"]
            self._spot.secret = self.cfg["exchange"]["api_secret"]
        await self._spot.load_markets()
        log.info("TrendExecutor en %s — mercado SPOT (sin apalancamiento)",
                 "PAPER" if self.paper_mode else "LIVE")

    async def close(self):
        if self._spot:
            await self._spot.close()

    async def get_prices(self, symbols: list[str]) -> dict[str, float]:
        """
        Precio spot actual de cada símbolo.

        Se instrumenta cada llamada (SLO-4 de docs/slos.md): si anduvo y cuánto
        tardó. Las dos cosas juntas, porque la pregunta operativa es una sola —
        ¿el exchange está respondiendo? Una tasa de error del 0% con 30 segundos
        de latencia es tan mala como un 50% de fallas.
        """
        out: dict[str, float] = {}
        for s in symbols:
            t0 = time.monotonic()
            try:
                t = await self._spot.fetch_ticker(spot_symbol(s))
                out[s] = float(t["last"])
                await metricas.registrar_llamada_externa(
                    "fetch_ticker", True, time.monotonic() - t0)
            except Exception as e:
                log.error("No se pudo leer el precio de %s: %s", s, e)
                await metricas.registrar_llamada_externa(
                    "fetch_ticker", False, time.monotonic() - t0)
        return out

    async def reconciliar_con_el_exchange(self, holdings: dict[str, float],
                                          tolerancia: float = 0.02) -> list[str]:
        """
        Compara lo que el bot CREE tener contra lo que el exchange dice que tiene.

        POR QUÉ EXISTE (F1-A, 10/09/2026). En live, `execute_order` manda la
        orden a Binance y **después** la registra en `trend_trades`. Entre esas
        dos cosas no hay nada que las ate: si el proceso muere en el medio, la
        plata se movió de verdad y la base no se enteró. Al reiniciar, el
        portfolio se reconstruye desde esa tabla y el bot cree tener un efectivo
        que ya gastó.

        No se puede resolver escribiendo primero y operando después: quedaría el
        problema simétrico —una orden registrada que nunca se ejecutó— que es
        igual de malo. **El exchange es la fuente de verdad de lo que se ejecutó,
        y la única salida honesta es preguntarle.**

        Devuelve la lista de símbolos que no cuadran. Vacía = todo en orden.

        En PAPER devuelve vacío sin consultar: no hay posiciones reales contra
        las cuales comparar, y fingir que se reconcilió sería peor que no
        hacerlo.

        La tolerancia del 2% cubre el polvo de los redondeos del exchange. No
        cubre una orden entera perdida, que es lo que se busca.
        """
        if self.paper_mode:
            return []

        try:
            balance = await self._spot.fetch_balance()
        except Exception as e:
            # Que no se pueda consultar NO es lo mismo que estar descuadrado.
            # Se avisa y se sigue: negarse a arrancar porque Binance no contesta
            # dejaría al bot afuera por un problema de red.
            log.error("No se pudo reconciliar con el exchange: %s", e)
            return []

        descuadrados = []
        for symbol, esperado in holdings.items():
            base = spot_symbol(symbol).split("/")[0]
            real = float((balance.get("total") or {}).get(base) or 0.0)
            if abs(real - esperado) > max(abs(esperado) * tolerancia, 1e-8):
                descuadrados.append(symbol)
                log.error(
                    "DESCUADRE en %s: la base dice %.8f y el exchange dice %.8f. "
                    "Puede haber una orden ejecutada que no quedó registrada.",
                    symbol, esperado, real)

        if not descuadrados:
            log.info("Reconciliación con el exchange: OK (%d símbolos)", len(holdings))
        return descuadrados

    # Si el último cierre diario es más viejo que esto, algo está roto en el
    # collector y el bot NO debe operar: decidir con precios de hace días es
    # peor que no decidir.
    MAX_STALENESS_DAYS = 3

    async def get_daily_history(self, symbols: list[str],
                                days: int) -> tuple[dict[str, list[float]], bool]:
        """
        Cierres diarios desde `candles` (la misma fuente del backtest).

        Devuelve (historiales, datos_frescos).

        Toma los últimos N días DISPONIBLES, no los últimos N de calendario: si
        el collector estuvo caído una semana, pedir "los últimos 250 días" por
        fecha devolvería 243 y el bot se quedaría sin media móvil justo cuando
        más la necesita.

        Los historiales salen ALINEADOS: si a un símbolo le falta un día, ese
        día se descarta para todos. Un historial corrido calcularía la media
        contra fechas equivocadas, en silencio — el peor tipo de error.
        """
        rows = await db.fetch_all(
            """
            SELECT symbol, dia, cierre FROM (
                SELECT symbol,
                       (timestamp AT TIME ZONE 'UTC')::date AS dia,
                       (ARRAY_AGG(close ORDER BY timestamp DESC))[1] AS cierre
                FROM candles
                WHERE timeframe = '1h' AND symbol = ANY(%s)
                GROUP BY symbol, dia
            ) t ORDER BY dia DESC LIMIT %s
            """,
            (symbols, (days + 10) * len(symbols)),
        )
        # Las claves son `date` (vienen de un DATE de Postgres). Estaba anotado
        # como `object`, y eso ocultaba que `completos[-1]` se usa para restar
        # fechas cuatro lineas mas abajo — el candado de frescura. Con el tipo
        # correcto, si algun dia la query devolviera otra cosa, se ve al chequear.
        por_dia: dict[date, dict[str, float]] = {}
        for r in rows or []:
            por_dia.setdefault(r["dia"], {})[r["symbol"]] = float(r["cierre"])

        completos = sorted(d for d, v in por_dia.items() if len(v) == len(symbols))
        if not completos:
            log.error("No hay ni un día con datos de todos los símbolos")
            return {s: [] for s in symbols}, False

        hist = {s: [por_dia[d][s] for d in completos] for s in symbols}
        descartados = len(por_dia) - len(completos)
        if descartados:
            log.warning("%d días descartados por incompletos (falta algún símbolo)",
                        descartados)

        atraso = (datetime.now(UTC).date() - completos[-1]).days
        fresco = atraso <= self.MAX_STALENESS_DAYS
        if not fresco:
            log.error("Datos ATRASADOS %d días (último cierre: %s). El bot NO opera "
                      "hasta que el collector se ponga al día.", atraso, completos[-1])
        return hist, fresco

    async def execute_order(self, symbol: str, usd_amount: float, price: float,
                            reason: str, is_paper: bool = True) -> dict | None:
        """
        Ejecuta una orden. `usd_amount` positivo = comprar, negativo = vender.
        Devuelve el fill registrado, o None si no se pudo.
        """
        side = "BUY" if usd_amount > 0 else "SELL"
        usd = abs(usd_amount)
        if usd < 10:      # mínimo de Binance; por debajo no vale la pena
            log.info("Orden de $%.2f en %s ignorada (debajo del mínimo)", usd, symbol)
            return None

        # El candado va ACÁ, donde se hace la división, y no en el llamador
        # (F1-D, 10/09/2026). Hoy `trend_cycle` filtra los precios falsos antes
        # de llamar, así que esto no cambia nada del camino actual — pero esa
        # protección no la hereda ningún llamador nuevo. Medido sin el candado:
        # precio 0.0 tira ZeroDivisionError y se cae el ciclo entero; precio
        # -100 devuelve una cantidad NEGATIVA en silencio, que es peor.
        if price is None or price <= 0 or price != price:      # NaN != NaN
            log.error("Precio inválido para %s (%r): la orden NO se ejecuta",
                      symbol, price)
            return None

        qty = usd / price
        fee = usd * self.cost_rate

        if not self.paper_mode:
            try:
                o = await self._spot.create_market_order(
                    spot_symbol(symbol), side.lower(), qty)
                price = float(o.get("average") or price)
                qty = float(o.get("filled") or qty)
                usd = qty * price
            except Exception as e:
                log.error("Orden %s %s falló: %s", side, symbol, e, exc_info=True)
                return None

        await db.execute(
            """
            INSERT INTO trend_trades
                (timestamp, symbol, side, usd_amount, quantity, price, fee_usd,
                 reason, is_paper)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (datetime.now(UTC), symbol, side, usd, qty, price, fee,
             reason, is_paper),
        )
        log.info("%s %s $%.2f (%.6f @ %.2f) fee $%.2f — %s",
                 side, symbol, usd, qty, price, fee, reason)

        if self._notifier:
            try:
                await self._notifier.send_message(
                    f"{'🟢 COMPRA' if side == 'BUY' else '🔴 VENTA'} {symbol}\n"
                    f"Monto: ${usd:.2f} ({qty:.6f} @ ${price:,.2f})\n"
                    f"Motivo: {reason}")
            except Exception as e:
                log.warning("No se pudo notificar la orden: %s", e)

        return {"symbol": symbol, "side": side, "usd": usd, "qty": qty,
                "price": price, "fee": fee}
