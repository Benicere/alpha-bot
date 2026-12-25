"""
Pair freeze: si un par acumula 5 SL consecutivos sin TP/time, se freeza.

Caso real que justifico esto: ARIA cayo -80% en un dia (14/04/2026). El bot abrio
19 LONG consecutivos, todos con SL del 1.5%, antes de que se implementara el freeze.
La perdida total en ARIA fue ~$115. El freeze automatico habria cortado el sangrado
despues del 5to SL.

Mecanica:
- Cada vez que un trade cierra, se chequea si ese par tiene 5 SL en fila sin
  ningun TP/time entre ellos. Si si, se freeza (insert en frozen_pairs).
- Mientras esta freezeado, el signal_loop observa cada hora si las condiciones
  de recuperacion se cumplen (precio rebotado, funding neutral, volumen OK).
- Despues de FREEZE_MIN_HOURS, si las 3 condiciones se cumplen → unfreeze.
- Despues de FREEZE_ALERT_HOURS, si sigue mal → alerta manual por Telegram.
"""

import logging
from datetime import datetime, UTC

from src import db

log = logging.getLogger("alpha_bot.execution.risk.frozen_pairs")

# Cuantos SL consecutivos disparan el freeze.
CONSECUTIVE_SL_FREEZE = 5

# Minimo de horas freezado antes de poder ser descongelado automaticamente.
FREEZE_MIN_HOURS = 24

# Despues de cuantas horas alertar manualmente si sigue freezado.
FREEZE_ALERT_HOURS = 48

# Recuperacion del precio (% desde el minimo) requerida para descongelar.
UNFREEZE_PRICE_RECOVERY_PCT = 10.0

# Funding debe haber vuelto a zona "neutral" (entre P15 y P85).
UNFREEZE_FUNDING_PERCENTILE_MIN = 15.0
UNFREEZE_FUNDING_PERCENTILE_MAX = 85.0

# Set de pares (frozen_at.isoformat) que ya recibieron la alerta de 48h. Vive
# en memoria del proceso — si el bot reinicia mientras un par sigue freezeado
# >48h, puede mandar una alerta repetida (aceptable). Se limpia automaticamente
# cuando el par desaparece de frozen_pairs activos (descongelado).
_alerted_48h: set[str] = set()


async def check_and_freeze(symbol: str, exit_reason: str, is_paper: bool) -> bool:
    """
    Llamado despues de cada trade close. Devuelve True si recien freezamos.

    Solo cuenta SL — un TP o time_exit "rompe" la racha aunque sean intercalados.
    """
    if exit_reason != "stop_loss":
        return False

    # Chequear los ultimos N exits para ver si todos son SL
    rows = await db.fetch_all(
        """
        SELECT exit_reason FROM trades
        WHERE symbol = %s AND is_paper = %s AND exit_time IS NOT NULL
        ORDER BY exit_time DESC LIMIT %s
        """,
        (symbol, is_paper, CONSECUTIVE_SL_FREEZE),
    )

    if len(rows) < CONSECUTIVE_SL_FREEZE:
        return False
    if not all(r["exit_reason"] == "stop_loss" for r in rows):
        return False

    # No re-freezar si ya esta freezeado
    existing = await db.fetch_one(
        "SELECT id FROM frozen_pairs WHERE symbol = %s AND status = 'frozen'",
        (symbol,),
    )
    if existing:
        return False

    # Tomar precio actual de referencia para luego medir recuperacion
    price_row = await db.fetch_one(
        "SELECT close FROM candles WHERE symbol = %s ORDER BY timestamp DESC LIMIT 1",
        (symbol,),
    )
    current_price = float(price_row["close"]) if price_row else None

    await db.execute(
        """
        INSERT INTO frozen_pairs
            (symbol, reason, consecutive_sl, price_at_freeze, min_price, status)
        VALUES (%s, %s, %s, %s, %s, 'frozen')
        """,
        (symbol, f"{CONSECUTIVE_SL_FREEZE} consecutive SL",
         CONSECUTIVE_SL_FREEZE, current_price, current_price),
    )
    log.warning(
        "PAIR FROZEN: %s — %d consecutive SL. Entering observation mode.",
        symbol, CONSECUTIVE_SL_FREEZE,
    )
    return True


async def is_frozen(symbol: str) -> bool:
    """¿El par esta freezado en este momento?"""
    row = await db.fetch_one(
        "SELECT id FROM frozen_pairs WHERE symbol = %s AND status = 'frozen'",
        (symbol,),
    )
    return row is not None


async def observe(executor) -> list[dict]:
    """
    Observacion periodica de pares freezeados.

    Devuelve lista de eventos para Telegram:
      - {"type": "unfrozen", ...} si el par recupero condiciones
      - {"type": "alert", ...} si lleva mas de FREEZE_ALERT_HOURS sin recuperar
      - {"type": "observation", ...} para logging/Grafana

    Llamado desde el signal_loop una vez por ciclo (1h).
    """
    frozen_rows = await db.fetch_all(
        "SELECT * FROM frozen_pairs WHERE status = 'frozen'"
    )
    if not frozen_rows:
        # No hay pares freezeados, limpiar el tracker de alertas
        _alerted_48h.clear()
        return []

    # Housekeeping: sacar del set los alertados de pares que ya no estan freezeados
    active_keys = {f"{r['symbol']}|{r['frozen_at'].isoformat()}" for r in frozen_rows}
    _alerted_48h.intersection_update(active_keys)

    events: list[dict] = []
    now = datetime.now(UTC)

    for pair in frozen_rows:
        symbol = pair["symbol"]
        hours_frozen = (now - pair["frozen_at"]).total_seconds() / 3600

        # Precio actual
        price_row = await db.fetch_one(
            "SELECT close FROM candles WHERE symbol = %s ORDER BY timestamp DESC LIMIT 1",
            (symbol,),
        )
        current_price = float(price_row["close"]) if price_row else None

        # Actualizar min_price si cayo mas.
        #
        # `min_price` solo queda en None cuando `current_price` tambien lo esta
        # (no se pudo leer el precio), y en ese caso el `and` de abajo corta
        # antes de comparar. El invariante se cumplia, pero habia que deducirlo
        # leyendo tres lineas; ahora esta escrito y ademas es verificable.
        min_price = float(pair["min_price"]) if pair["min_price"] else current_price
        if current_price is not None and min_price is not None and current_price < min_price:
            min_price = current_price
            await db.execute(
                "UPDATE frozen_pairs SET min_price = %s WHERE id = %s",
                (min_price, pair["id"]),
            )

        # Funding actual
        funding_row = await db.fetch_one(
            """
            SELECT global_percentile FROM signal_rankings
            WHERE symbol = %s ORDER BY timestamp DESC LIMIT 1
            """,
            (symbol,),
        )
        funding_pct = float(funding_row["global_percentile"]) if funding_row else None

        # Volumen 24h (threshold del config: data.min_daily_volume_usd)
        volume_ok = False
        try:
            ticker = await executor.get_ticker_info(symbol)
            volume_24h = ticker.get("quoteVolume", 0) if ticker else 0
            min_volume_usd = executor.cfg["data"]["min_daily_volume_usd"]
            volume_ok = volume_24h >= min_volume_usd
        except Exception as e:
            log.debug("Volume check failed for frozen pair %s: %s", symbol, e)

        # Despues de FREEZE_MIN_HOURS, evaluar si se puede descongelar
        if hours_frozen >= FREEZE_MIN_HOURS:
            price_recovered = (
                current_price and min_price and min_price > 0 and
                (current_price - min_price) / min_price * 100 >= UNFREEZE_PRICE_RECOVERY_PCT
            )
            funding_neutral = (
                funding_pct is not None and
                UNFREEZE_FUNDING_PERCENTILE_MIN <= funding_pct <= UNFREEZE_FUNDING_PERCENTILE_MAX
            )

            if price_recovered and funding_neutral and volume_ok:
                await db.execute(
                    """
                    UPDATE frozen_pairs
                    SET status = 'released', unfrozen_at = %s,
                        unfreeze_reason = 'Auto: price recovered, funding neutral, volume OK'
                    WHERE id = %s
                    """,
                    (now, pair["id"]),
                )
                log.info("PAIR UNFROZEN: %s — conditions normalized.", symbol)
                events.append({
                    "type": "unfrozen", "symbol": symbol,
                    "price": current_price, "funding_pct": funding_pct,
                })
                continue

        # Alerta si lleva mucho tiempo sin recuperar (UNA sola vez por evento de freeze)
        alert_key = f"{symbol}|{pair['frozen_at'].isoformat()}"
        if hours_frozen >= FREEZE_ALERT_HOURS and alert_key not in _alerted_48h:
            events.append({
                "type": "alert", "symbol": symbol,
                "hours_frozen": round(hours_frozen, 1),
                "price": current_price,
                "price_at_freeze": float(pair["price_at_freeze"]) if pair["price_at_freeze"] else None,
                "min_price": min_price,
                "funding_pct": funding_pct,
                "volume_ok": volume_ok,
            })
            _alerted_48h.add(alert_key)

        # Observacion plana (para logging/Grafana)
        events.append({
            "type": "observation", "symbol": symbol,
            "hours_frozen": round(hours_frozen, 1),
            "price": current_price, "min_price": min_price,
            "funding_pct": funding_pct, "volume_ok": volume_ok,
        })

    return events
