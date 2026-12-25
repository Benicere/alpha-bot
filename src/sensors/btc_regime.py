"""
Sensor C: BTC regime watcher.

Chequea diariamente si BTC cruzo la SMA-200 (cambio de regimen bull/bear).
Manda Telegram cuando hay cruce.

Por que SMA-200: es el indicador de regimen mas estandar en cripto. BTC arriba
de SMA-200 -> bull regime. Abajo -> bear regime. El cruce indica cambio estructural.

NO toma decisiones. Solo informa. Los pares de la whitelist ya fueron validados
en BULL y BEAR por el pair ranking (PF > 1.3 en ambos), pero saber el regimen
ayuda a poner contexto durante rachas malas.
"""

import logging
from datetime import datetime, timedelta, UTC

from src import db

log = logging.getLogger("alpha_bot.sensors.btc_regime")

SMA_PERIOD = 200  # dias
# Solo chequear una vez cada N horas para no spammear queries
CHECK_INTERVAL_HOURS = 24


def compute_regime(closes: list[float]) -> dict | None:
    """
    Funcion pura: dado N+1 closes diarios (ordenados ascendente, mas reciente al
    final), calcula la SMA y el regimen actual.

    Args:
        closes: lista de N+1 floats donde N = SMA_PERIOD. Mas reciente al final.

    Returns:
        dict con sma, current_price, regime ("bull"/"bear"), distance_pct
        o None si no hay datos suficientes.
    """
    if len(closes) < SMA_PERIOD + 1:
        return None

    window = closes[-SMA_PERIOD:]
    sma = sum(window) / SMA_PERIOD
    current = closes[-1]
    distance_pct = (current - sma) / sma * 100

    return {
        "sma": sma,
        "current_price": current,
        "regime": "bull" if current > sma else "bear",
        "distance_pct": distance_pct,
    }


class BtcRegimeWatcher:
    """Mantiene en memoria el ultimo regimen visto para detectar cruces."""

    def __init__(self, notifier=None):
        self.notifier = notifier
        self._current_regime: str | None = None
        self._last_check_at: datetime | None = None

    async def evaluate(self) -> None:
        """Chequea BTC vs SMA-200 si paso el intervalo, y alerta si hubo cruce."""
        now = datetime.now(UTC)
        if self._last_check_at and now - self._last_check_at < timedelta(hours=CHECK_INTERVAL_HOURS):
            return

        # Traer los ultimos SMA_PERIOD + 1 closes diarios de BTC.
        # Usamos timeframe '1h' agrupado a daily porque el bot solo tiene 1h candles.
        # IMPORTANTE: tomamos el close de la ULTIMA candle del dia (close diario real)
        # via DISTINCT ON (DATE(timestamp)) ORDER BY DATE, timestamp DESC.
        # Antes (29/05/2026) usaba MAX(close), lo cual tomaba la candle horaria con
        # cierre mas alto del dia — sesgo alcista de 1-3% en cada close diario, que
        # se acumulaba en la SMA-200 desplazandola hacia arriba.
        rows = await db.fetch_all(
            """
            SELECT day, close FROM (
                SELECT DISTINCT ON (DATE(timestamp))
                       DATE(timestamp) as day,
                       close,
                       timestamp
                FROM candles
                WHERE symbol = 'BTC/USDT:USDT' AND timeframe = '1h'
                  AND timestamp >= NOW() - INTERVAL '210 days'
                ORDER BY DATE(timestamp), timestamp DESC
            ) AS daily_closes
            ORDER BY day
            """,
        )
        if not rows or len(rows) < SMA_PERIOD + 1:
            log.debug("BTC regime: insufficient candles (got %d)", len(rows) if rows else 0)
            return

        closes = [float(r["close"]) for r in rows]
        regime_info = compute_regime(closes)
        if regime_info is None:
            return

        new_regime = regime_info["regime"]
        self._last_check_at = now

        if self._current_regime is None:
            # Primer chequeo, solo guardar estado
            self._current_regime = new_regime
            log.info("BTC regime initialized: %s (price=$%.0f, SMA-200=$%.0f)",
                     new_regime, regime_info["current_price"], regime_info["sma"])
            return

        if new_regime != self._current_regime:
            log.info("BTC regime CHANGED: %s -> %s", self._current_regime, new_regime)
            if self.notifier:
                try:
                    await self.notifier.notify_btc_regime_change(
                        old_regime=self._current_regime,
                        new_regime=new_regime,
                        current_price=regime_info["current_price"],
                        sma=regime_info["sma"],
                        distance_pct=regime_info["distance_pct"],
                    )
                except Exception as e:
                    log.error("Failed to send BTC regime alert: %s", e)
            # El estado se actualiza aunque no haya notifier — antes quedaba
            # adentro del `if self.notifier` y sin Telegram el sensor nunca
            # registraba el cruce (log repetido en cada chequeo).
            self._current_regime = new_regime
