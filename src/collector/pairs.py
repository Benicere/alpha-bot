"""
Discovery de pares en Binance Futures con filtros de calidad.

Las listas (NON_CRYPTO_BASES, PERMANENT_BLACKLIST) y constantes (MIN_HISTORY_YEARS)
viven en config/pairs.yaml. Acá solo está la lógica de fetch + filtrado.
"""

import logging
from datetime import datetime, timedelta, UTC

import ccxt.async_support as ccxt

from src import pairs as pair_registry

log = logging.getLogger("alpha_bot.collector.pairs")


async def fetch_top_pairs(
    count: int,
    min_volume_usd: float,
    exchange=None,
) -> list[str]:
    """
    Discover top perpetual futures pairs that pass all quality filters.

    Filtros aplicados (todos deben pasar):
    1. USDT perpetual swap en Binance Futures, activo
    2. No es activo no-cripto tokenizado (commodity, forex, stock)
    3. No está en la blacklist permanente (manipulación confirmada)
    4. Volumen >= min_volume_usd en últimas 24h
    5. Al menos N años de historia de funding rate en Binance (config/pairs.yaml)
    """
    min_history_years = pair_registry.min_history_years()

    _owns_exchange = exchange is None
    if _owns_exchange:
        exchange = ccxt.binance({"options": {"defaultType": "future"}, "enableRateLimit": True})
        await exchange.load_markets()

    try:
        tickers = await exchange.fetch_tickers()

        # Pass 1: filtros básicos (no-cripto, blacklist, volumen, perpetual)
        candidates = []
        for symbol, ticker in tickers.items():
            if ":USDT" not in symbol or "/USDT:" not in symbol:
                continue
            if pair_registry.is_blacklisted(symbol):
                log.debug("Skipping blacklisted/non-crypto pair: %s", symbol)
                continue
            market = exchange.markets.get(symbol)
            if not market or not market.get("active"):
                continue
            if market.get("expiry") or market.get("type") != "swap":
                continue
            vol = ticker.get("quoteVolume") or 0
            if vol >= min_volume_usd:
                candidates.append((symbol, vol))

        # Sort por volumen descendente, top N antes del check de historia
        candidates.sort(key=lambda x: x[1], reverse=True)
        top_candidates = candidates[:count]

        # Pass 2: historia mínima en Binance
        approved = []
        for symbol, vol in top_candidates:
            has_history = await _has_binance_history(symbol, exchange, min_history_years)
            if has_history:
                approved.append((symbol, vol))
            else:
                log.info(
                    "Skipping %s — less than %d years of funding history on Binance",
                    symbol, min_history_years,
                )

        result = [s for s, _ in approved]
        log.info(
            "Collector: %d candidates → %d approved after history filter (min %dy)",
            len(top_candidates), len(result), min_history_years,
        )
        return result

    finally:
        if _owns_exchange:
            await exchange.close()


async def _has_binance_history(symbol: str, exchange, min_history_years: int) -> bool:
    """
    Verifica si Binance tiene al menos `min_history_years` de funding rate para este par.
    Hace fetch desde la fecha de lanzamiento de Binance Futures (Sep 2019), limit=1.
    Si el primer registro es más viejo que el cutoff, el par tiene suficiente historia.
    """
    try:
        cutoff = datetime.now(UTC) - timedelta(days=365 * min_history_years)
        binance_launch_ms = int(datetime(2019, 9, 1, tzinfo=UTC).timestamp() * 1000)
        history = await exchange.fetch_funding_rate_history(symbol, since=binance_launch_ms, limit=1)
        if not history:
            return False
        first_ts = history[0].get("timestamp")
        if first_ts is None:
            return False
        first_date = datetime.fromtimestamp(first_ts / 1000, tz=UTC)
        return first_date <= cutoff
    except Exception as e:
        log.warning("History check failed for %s: %s — skipping pair", symbol, e)
        return False


def get_whitelist_pairs(cfg: dict | None = None) -> list[str]:
    """
    Devuelve la whitelist activa.

    El parámetro `cfg` se mantiene por compatibilidad con código viejo, pero se ignora —
    la fuente de verdad es config/pairs.yaml a través de src.pairs.
    """
    return pair_registry.whitelist()


async def update_monitored_pairs(pairs_list: list[str], db_module):
    """Persiste los pares monitoreados actuales en la base de datos."""
    now = datetime.now(UTC)

    for symbol in pairs_list:
        await db_module.execute(
            """
            INSERT INTO monitored_pairs (symbol, is_active, last_updated)
            VALUES (%s, TRUE, %s)
            ON CONFLICT (symbol) DO UPDATE
            SET is_active = TRUE, last_updated = %s
            """,
            (symbol, now, now),
        )

    if pairs_list:
        await db_module.execute(
            """
            UPDATE monitored_pairs SET is_active = FALSE
            WHERE symbol != ALL(%s) AND is_active = TRUE
            """,
            (pairs_list,),
        )
