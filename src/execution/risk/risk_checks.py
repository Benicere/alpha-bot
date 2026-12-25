"""
Pre-trade risk checks: la coleccion de filtros que deben pasar antes de abrir un trade.

Ordenamos los checks de mas barato a mas costoso (los rapidos primero):
1. Circuit breaker activo (memoria)
2. Pair freezeado (1 query)
3. Slots ocupados (1 query)
4. Posicion duplicada (1 query)
5. Liquidity (request a Binance)
6. Drawdown diario (1 query)
7. Drawdown total (1 query)

Si alguno falla, devolvemos (False, reason) y el resto no se evalua.
"""

import logging
from datetime import datetime, UTC

from src import db
from src.execution.risk.circuit_breaker import CircuitBreaker
from src.execution.risk.liquidity import check_liquidity
from src.execution.risk import frozen_pairs as fp

log = logging.getLogger("alpha_bot.execution.risk.checks")


async def can_open_trade(
    symbol: str,
    equity: float,
    cb: CircuitBreaker,
    max_open_positions: int,
    max_daily_drawdown_pct: float,
    max_total_drawdown_pct: float,
    executor=None,
) -> tuple[bool, str]:
    """
    Devuelve (allowed, reason).

    Si en el camino se viola el threshold de drawdown, dispara el circuit breaker
    para que no se siga intentando abrir trades durante la cooldown.
    """
    # 1. Circuit breaker
    active, msg = await cb.is_active()
    if active:
        # `is_active` devuelve (True, str) o (False, None) — nunca (True, None).
        # El fallback hace explícito ese invariante en vez de confiar en él: si
        # algún día cambia, el log dice "sin detalle" en lugar de "None", y esta
        # función sigue cumpliendo su firma de devolver siempre un motivo.
        return False, msg or "circuit breaker activo (sin detalle)"

    # 2. Pair freeze
    if await fp.is_frozen(symbol):
        return False, f"{symbol} is frozen (consecutive SL — under observation)"

    # 3. Slots ocupados
    open_count = await _count_open_positions()
    if open_count >= max_open_positions:
        return False, f"Max positions reached ({open_count}/{max_open_positions})"

    # 4. Posicion duplicada (no abrir 2 trades en el mismo simbolo)
    if await _has_open_position(symbol):
        return False, f"Already have open position in {symbol}"

    # 5. Liquidez
    if executor is not None:
        ok, reason = await check_liquidity(symbol, executor)
        if not ok:
            return False, reason

    # 6. Drawdown diario
    daily_dd = await _get_daily_drawdown(equity)
    if daily_dd >= max_daily_drawdown_pct:
        reason = f"Daily drawdown {daily_dd:.1f}% >= {max_daily_drawdown_pct}%"
        await cb.trigger(reason)
        return False, f"Daily drawdown limit hit: {daily_dd:.1f}%"

    # 7. Drawdown total
    total_dd = await _get_total_drawdown(equity)
    if total_dd >= max_total_drawdown_pct:
        reason = f"Total drawdown {total_dd:.1f}% >= {max_total_drawdown_pct}%"
        await cb.trigger(reason)
        return False, f"Total drawdown limit hit: {total_dd:.1f}%"

    return True, "OK"


async def _count_open_positions() -> int:
    row = await db.fetch_one("SELECT COUNT(*) as cnt FROM trades WHERE exit_time IS NULL")
    return row["cnt"] if row else 0


async def _has_open_position(symbol: str) -> bool:
    row = await db.fetch_one(
        "SELECT COUNT(*) as cnt FROM trades WHERE symbol = %s AND exit_time IS NULL",
        (symbol,),
    )
    return (row["cnt"] if row else 0) > 0


async def _get_daily_drawdown(current_equity: float) -> float:
    """
    DD desde el equity al cierre del dia anterior (= ultimo snapshot < 00:00 UTC).

    Antes tomabamos el primer snapshot DESPUES de las 00:00, lo que era fragil:
    si el bot reiniciaba durante el dia y perdia los snapshots tempranos, el
    "equity de inicio del dia" pasaba a ser uno del medio del dia y el DD
    subestimaba lo perdido. Tomar el ultimo snapshot ANTES de las 00:00 es
    equivalente al cierre del dia anterior y sobrevive reinicios.
    """
    today_start = datetime.now(UTC).replace(
        hour=0, minute=0, second=0, microsecond=0,
    )
    row = await db.fetch_one(
        "SELECT equity FROM portfolio_snapshots "
        "WHERE timestamp < %s ORDER BY timestamp DESC LIMIT 1",
        (today_start,),
    )
    if not row:
        return 0.0
    start_equity = row["equity"]
    if start_equity <= 0:
        return 0.0
    return max(0.0, (start_equity - current_equity) / start_equity * 100)


async def _get_total_drawdown(current_equity: float) -> float:
    """DD desde el peak historico de equity."""
    row = await db.fetch_one("SELECT MAX(peak_equity) as peak FROM portfolio_snapshots")
    if not row or row["peak"] is None:
        return 0.0
    peak = row["peak"]
    if peak <= 0:
        return 0.0
    return max(0.0, (peak - current_equity) / peak * 100)
