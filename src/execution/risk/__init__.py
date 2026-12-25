"""
Paquete `risk`: pre-trade checks, circuit breaker, liquidity, pair freeze.

API publica:
    - RiskManager: la fachada que el resto del bot consume.
    - CONSECUTIVE_SL_FREEZE y demas constantes de freeze para test/main.

El threshold de volumen vive en config/infra.yaml > data.min_daily_volume_usd
(Mandamiento 1) — se lee en runtime desde executor.cfg.

Internamente delega a modulos especializados — un Mandamiento 3 ("un archivo,
una responsabilidad"). El RiskManager queda como orquestador delgado.
"""

import logging

from src import db
from src.execution.risk.circuit_breaker import CircuitBreaker
from src.execution.risk.liquidity import check_liquidity
from src.execution.risk import frozen_pairs as fp
from src.execution.risk.risk_checks import can_open_trade
from src.execution.risk.frozen_pairs import (
    CONSECUTIVE_SL_FREEZE,
    FREEZE_MIN_HOURS,
    FREEZE_ALERT_HOURS,
    UNFREEZE_PRICE_RECOVERY_PCT,
    UNFREEZE_FUNDING_PERCENTILE_MIN,
    UNFREEZE_FUNDING_PERCENTILE_MAX,
)

log = logging.getLogger("alpha_bot.execution.risk")

__all__ = [
    "RiskManager",
    "CONSECUTIVE_SL_FREEZE",
    "FREEZE_MIN_HOURS",
    "FREEZE_ALERT_HOURS",
    "UNFREEZE_PRICE_RECOVERY_PCT",
    "UNFREEZE_FUNDING_PERCENTILE_MIN",
    "UNFREEZE_FUNDING_PERCENTILE_MAX",
]


class RiskManager:
    """
    Fachada de risk management. La interfaz que ve el resto del bot.

    Delega a los modulos especializados:
      - circuit_breaker.CircuitBreaker para el freno global.
      - liquidity.check_liquidity para el filtro de volumen.
      - frozen_pairs.* para el sistema de freeze por SL consecutivos.
      - risk_checks.can_open_trade para orquestar todos los checks pre-trade.
    """

    def __init__(self, cfg: dict):
        risk = cfg["risk"]
        self.max_position_pct = risk["max_position_pct"]
        self.max_open_positions = risk["max_open_positions"]
        self.max_daily_drawdown_pct = risk["max_daily_drawdown_pct"]
        self.max_total_drawdown_pct = risk["max_total_drawdown_pct"]
        self.is_paper = cfg["paper_trading"]["enabled"]

        self._circuit_breaker = CircuitBreaker(
            cooldown_hours=risk["circuit_breaker_cooldown_hours"],
        )

    async def init(self) -> None:
        """Carga estado persistente desde DB al iniciar el bot."""
        await self._circuit_breaker.init_from_db()

        # Log de pares freezeados al arrancar (informativo)
        frozen = await db.fetch_all(
            "SELECT symbol, consecutive_sl, frozen_at FROM frozen_pairs WHERE status = 'frozen'"
        )
        for f in frozen:
            log.warning(
                "Pair frozen (restored): %s — %d consecutive SL since %s",
                f["symbol"], f["consecutive_sl"], f["frozen_at"],
            )

    # --- Circuit breaker delegado --------------------------------------

    async def trigger_circuit_breaker(self, reason: str) -> None:
        await self._circuit_breaker.trigger(reason)

    # --- Pair freeze delegado ------------------------------------------

    async def check_and_freeze_pair(self, symbol: str, exit_reason: str) -> bool:
        return await fp.check_and_freeze(symbol, exit_reason, self.is_paper)

    async def is_pair_frozen(self, symbol: str) -> bool:
        return await fp.is_frozen(symbol)

    async def observe_frozen_pairs(self, executor) -> list[dict]:
        return await fp.observe(executor)

    # --- Liquidez delegada ---------------------------------------------

    async def check_liquidity(self, symbol: str, executor) -> tuple[bool, str]:
        return await check_liquidity(symbol, executor)

    # --- Pre-trade check ------------------------------------------------

    async def can_open_trade(self, symbol: str, equity: float, executor=None) -> tuple[bool, str]:
        """Pre-trade check completo. Devuelve (allowed, reason)."""
        return await can_open_trade(
            symbol=symbol,
            equity=equity,
            cb=self._circuit_breaker,
            max_open_positions=self.max_open_positions,
            max_daily_drawdown_pct=self.max_daily_drawdown_pct,
            max_total_drawdown_pct=self.max_total_drawdown_pct,
            executor=executor,
        )

    # --- Position sizing -----------------------------------------------

    def compute_stake(self, cash: float, open_positions: int, equity: float) -> float:
        """
        Position sizing: reparte el cash entre slots libres, con un TOPE por
        posicion de `max_position_pct` del equity.

        cash ya tiene descontados los stakes de las posiciones abiertas, asi que
        dividirlo por (max_open_positions - open_positions) distribuye lo libre
        de forma pareja. El tope `max_position_pct * equity` evita que una sola
        posicion concentre todo el capital — sin el tope, con 1 slot libre el
        bot deployaba ~100% del equity en un trade, mucho mas agresivo de lo que
        asumian los stress tests (Monte Carlo) que usan max_position_pct.

        Cambiado 04/06/2026: antes el tope no se aplicaba (compute_stake hacia
        solo cash/free_slots). Ver config/user.yaml > risk.max_position_pct.
        """
        free_slots = self.max_open_positions - open_positions
        if free_slots <= 0:
            return 0.0
        even_split = cash / free_slots
        cap = self.max_position_pct * equity
        return round(min(even_split, cap), 2)
