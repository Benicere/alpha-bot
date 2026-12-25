"""
Circuit breaker: frena al bot si la perdida diaria/total supera un threshold.

Diseno:
- Hay como mucho UN registro vivo en la tabla circuit_breaker_state.
- El estado es persistente: si el bot reinicia con el breaker activo, lo
  restaura desde DB en lugar de dejar el bot "olvidado" del freno.
- El breaker se activa por sobre-drawdown diario o total. Tiene cooldown
  configurable; al expirar se borra solo del DB.
"""

import logging
from datetime import datetime, timedelta, UTC

from src import db

log = logging.getLogger("alpha_bot.execution.risk.circuit_breaker")


class CircuitBreaker:
    """Encapsula el estado del circuit breaker (activo o no, hasta cuando)."""

    def __init__(self, cooldown_hours: float):
        self.cooldown_hours = cooldown_hours
        # `_until` es None cuando no esta activo, o un datetime UTC cuando si.
        self._until: datetime | None = None

    async def init_from_db(self) -> None:
        """Recupera el estado al iniciar el bot. Si expiro, lo limpia."""
        row = await db.fetch_one(
            "SELECT active_until, reason FROM circuit_breaker_state "
            "ORDER BY id DESC LIMIT 1"
        )
        if not row or not row["active_until"]:
            return
        active_until = row["active_until"]
        now = datetime.now(UTC)
        if active_until > now:
            self._until = active_until
            log.warning(
                "Circuit breaker restored from DB — active until %s (reason: %s)",
                active_until.isoformat(), row["reason"],
            )
        else:
            await db.execute("DELETE FROM circuit_breaker_state")
            log.info("Circuit breaker in DB already expired — cleared")

    async def trigger(self, reason: str) -> None:
        """Activa el breaker por `cooldown_hours` y persiste a DB."""
        self._until = datetime.now(UTC) + timedelta(hours=self.cooldown_hours)
        log.warning(
            "CIRCUIT BREAKER triggered: %s. Trading paused until %s",
            reason, self._until.isoformat(),
        )
        await db.execute("DELETE FROM circuit_breaker_state")
        await db.execute(
            "INSERT INTO circuit_breaker_state (active_until, reason) VALUES (%s, %s)",
            (self._until, reason),
        )

    async def is_active(self) -> tuple[bool, str | None]:
        """
        Devuelve (activo, mensaje). Si esta activo pero ya expiro, lo desactiva
        on-demand y devuelve (False, None).
        """
        if self._until is None:
            return False, None
        now = datetime.now(UTC)
        if now >= self._until:
            self._until = None
            await db.execute("DELETE FROM circuit_breaker_state")
            log.info("Circuit breaker expired — trading resumed")
            return False, None
        return True, f"Circuit breaker active until {self._until.isoformat()}"
