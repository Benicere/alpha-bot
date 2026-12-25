"""
Trader DeepSeek — precios (I/O: red).

- Cripto (BTC, ETH): Binance SPOT vía ccxt, solo lectura. Las mismas llamadas del
  trend, así que se siguen contando en el SLO-4 ("Binance responde").
- ETFs (SPY, QQQ, GLD, TLT, USO): la API de gráficos de Yahoo Finance, gratis y
  sin clave. Probada desde el VPS el 02/11/2026: responde, aunque las IPs de
  datacenter a veces reciben un 429, y por eso se reintenta. NO se cuenta en el
  SLO-4: es otra fuente, y mezclarla haría que una caída de Yahoo pareciera una de
  Binance.

Con horizontes de días a meses, la demora de los datos gratuitos no importa: el
modelo decide después del cierre y las órdenes de ETFs salen en la apertura.

Si falta el precio de un activo, quien llama no opera (mismo criterio que F1-E
del trend: sin saber cuánto vale la cartera entera, cualquier orden es a ciegas).
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any

import aiohttp
import ccxt.async_support as ccxt

from src.llm_trader import core
from src.utils import metricas

log = logging.getLogger("alpha_bot.llm_trader.mercado")

YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{simbolo}?range={rango}&interval=1d"
# Los cinco ETFs en un solo pedido (lo usa el vigía de la 6, cada minuto con la
# bolsa abierta). Probado el 16/11/2026: trae precio y horario de la sesión.
YAHOO_LOTE = "https://query1.finance.yahoo.com/v7/finance/spark?symbols={}&range=1d&interval=1d"
# Sin un User-Agent de navegador, Yahoo contesta 429 a casi todo.
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko)"
ESPERAS_YAHOO = (0, 3, 10)
# Una misma respuesta de Yahoo se reusa durante un minuto. En la vuelta de una
# decisión se pedía el mismo gráfico hasta tres veces en segundos (los precios,
# el horario de Wall Street, el snapshot), y cada pedido de más es otra chance de
# un 429 desde la IP del datacenter: un precio que falta frena la decisión.
CACHE_YAHOO_S = 60.0


def _rango_yahoo(dias: int) -> str:
    """El rango más corto de Yahoo que cubre `dias` sesiones hábiles."""
    for limite, rango in ((4, "5d"), (20, "1mo"), (60, "3mo"), (250, "1y")):
        if dias <= limite:
            return rango
    return "2y"


class Mercado:
    def __init__(self) -> None:
        # `Any` y no `None`: se crean en init() porque abrir conexiones es async.
        self._binance: Any = None
        self._http: aiohttp.ClientSession | None = None
        # (símbolo, rango) -> (cuándo, respuesta). Acotado: cinco ETFs por tres rangos.
        self._cache_yahoo: dict[tuple[str, str], tuple[float, dict]] = {}

    async def init(self) -> None:
        self._binance = ccxt.binance({"options": {"defaultType": "spot"},
                                      "enableRateLimit": True})
        self._http = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=30), headers={"User-Agent": USER_AGENT})

    @property
    def binance(self) -> Any:
        """La conexión a Binance, para que el collector comparta su catálogo de
        mercados en vez de bajar otro (~112 MB menos). Solo se lee de ella."""
        return self._binance

    async def close(self) -> None:
        if self._binance:
            await self._binance.close()
        if self._http:
            await self._http.close()

    # ── Binance ─────────────────────────────────────────────────────────────
    async def _binance_llamar(self, nombre: str, coro) -> Any:
        t0 = time.monotonic()
        try:
            r = await coro
            await metricas.registrar_llamada_externa(nombre, True, time.monotonic() - t0)
            return r
        except Exception as e:
            await metricas.registrar_llamada_externa(nombre, False, time.monotonic() - t0)
            log.error("Binance %s falló: %s", nombre, e)
            return None

    # ── Yahoo ───────────────────────────────────────────────────────────────
    async def _yahoo(self, simbolo: str, rango: str) -> dict | None:
        assert self._http is not None, "Mercado.init() no se llamó"
        guardado = self._cache_yahoo.get((simbolo, rango))
        if guardado and time.monotonic() - guardado[0] < CACHE_YAHOO_S:
            return guardado[1]
        url = YAHOO.format(simbolo=simbolo, rango=rango)
        ultimo = ""
        for espera in ESPERAS_YAHOO:
            if espera:
                await asyncio.sleep(espera)
            try:
                async with self._http.get(url) as r:
                    if r.status == 200:
                        datos = await r.json(content_type=None)
                        resultado = ((datos.get("chart") or {}).get("result") or [None])[0]
                        if resultado:
                            self._cache_yahoo[(simbolo, rango)] = (time.monotonic(), resultado)
                            return resultado
                        ultimo = "respuesta sin datos"
                    else:
                        ultimo = f"HTTP {r.status}"
            except (aiohttp.ClientError, TimeoutError, ValueError) as e:
                ultimo = f"{type(e).__name__}: {e}"
        log.error("Yahoo %s falló tras %d intentos: %s", simbolo, len(ESPERAS_YAHOO), ultimo)
        return None

    @staticmethod
    def _barras_yahoo(r: dict) -> list[core.Barra]:
        q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
        aperturas, cierres = q.get("open") or [], q.get("close") or []
        out = []
        for i, ts in enumerate(r.get("timestamp") or []):
            inicio = datetime.fromtimestamp(ts, UTC)
            ap = aperturas[i] if i < len(aperturas) else None
            ci = cierres[i] if i < len(cierres) else None
            out.append(core.Barra(inicio, inicio.astimezone(core.NUEVA_YORK).date(),
                                  float(ap) if ap is not None else None,
                                  float(ci) if ci is not None else None))
        return out

    # ── Lo que usa el resto ─────────────────────────────────────────────────
    async def precios(self, claves: tuple[str, ...] | list[str] = core.CLAVES) -> dict[str, float]:
        """Precio actual de cada activo. Los que fallan, simplemente no están."""
        out: dict[str, float] = {}
        for c in claves:
            a = core.POR_CLAVE[c]
            if a.tipo == "cripto":
                t = await self._binance_llamar("fetch_ticker",
                                               self._binance.fetch_ticker(a.fuente))
                px = (t or {}).get("last")
            else:
                r = await self._yahoo(a.fuente, "5d")
                px = ((r or {}).get("meta") or {}).get("regularMarketPrice")
            if px and float(px) > 0:
                out[c] = float(px)
        return out

    async def barras(self, clave: str, dias: int = core.DIAS_HISTORIA) -> list[core.Barra]:
        """Barras diarias, de la más vieja a la más nueva. Vacío si falló."""
        a = core.POR_CLAVE[clave]
        if a.tipo == "cripto":
            filas = await self._binance_llamar(
                "fetch_ohlcv", self._binance.fetch_ohlcv(a.fuente, "1d", limit=min(dias, 1000)))
            out = []
            for ts, ap, _hi, _lo, ci, _vol in filas or []:
                inicio = datetime.fromtimestamp(ts / 1000, UTC)
                out.append(core.Barra(inicio, inicio.date(), float(ap), float(ci)))
            return out
        r = await self._yahoo(a.fuente, _rango_yahoo(dias))
        return self._barras_yahoo(r) if r else []

    @staticmethod
    def sesion_abierta(meta: dict | None) -> bool:
        """¿Está abierta la sesión regular según el `meta` de Yahoo de un ETF?"""
        sesion = ((meta or {}).get("currentTradingPeriod") or {}).get("regular")
        if not sesion:
            return False
        ahora = datetime.now(UTC).timestamp()
        return float(sesion.get("start", 0)) <= ahora < float(sesion.get("end", 0))

    async def wall_street_abierto(self) -> bool:
        r = await self._yahoo("SPY", "5d")
        return self.sesion_abierta((r or {}).get("meta"))

    async def etfs_en_vivo(self) -> tuple[dict[str, float], bool] | None:
        """
        El precio de los cinco ETFs en UN pedido, y si Wall Street está abierto.
        None si Yahoo no contestó. Un solo intento: quien lo llama vuelve a
        preguntar en un minuto, y reintentar acá frenaría al vigía.
        """
        assert self._http is not None, "Mercado.init() no se llamó"
        etfs = [a for a in core.ACTIVOS if a.tipo == "etf"]
        url = YAHOO_LOTE.format(",".join(a.fuente for a in etfs))
        try:
            async with self._http.get(url) as r:
                if r.status != 200:
                    log.warning("Yahoo (lote) contestó HTTP %s", r.status)
                    return None
                datos = await r.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as e:
            log.warning("Yahoo (lote) falló: %s: %s", type(e).__name__, e)
            return None
        por_fuente = {a.fuente: a.clave for a in etfs}
        precios: dict[str, float] = {}
        abierto = False
        for res in ((datos or {}).get("spark") or {}).get("result") or []:
            meta = ((res.get("response") or [{}])[0] or {}).get("meta") or {}
            clave = por_fuente.get(str(res.get("symbol")))
            px = meta.get("regularMarketPrice")
            if clave and px and float(px) > 0:
                precios[clave] = float(px)
            if clave == "SPY":
                abierto = self.sesion_abierta(meta)
        return precios, abierto
