"""
Tests de risk_checks.can_open_trade — el gatekeeper antes de abrir un trade.

Por que existe:
can_open_trade hace 7 chequeos en orden antes de permitir cualquier trade.
Cualquier cambio en el orden, logica o thresholds puede dejar pasar trades
que deberian bloquearse. Esta funcion es UNICA — todo trade pasa por aca.

Orden de chequeos validados:
1. Circuit breaker activo  → bloquea
2. Par freezeado           → bloquea
3. Slots ocupados          → bloquea
4. Posicion duplicada      → bloquea
5. Liquidez insuficiente   → bloquea
6. Daily DD >= threshold   → bloquea + dispara CB
7. Total DD >= threshold   → bloquea + dispara CB

Estrategia: mockear cada dependencia (CB, fp, db queries, executor).
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.execution.risk.risk_checks import can_open_trade


# -- Helpers -----------------------------------------------------------------

def _mock_cb(active: bool = False, msg: str | None = None):
    """Mock de CircuitBreaker con is_active configurable."""
    cb = MagicMock()
    cb.is_active = AsyncMock(return_value=(active, msg))
    cb.trigger = AsyncMock()
    return cb


def _mock_executor(volume: float = 50_000_000):
    """Mock de executor con get_ticker_info devolviendo volumen configurable."""
    ex = MagicMock()
    ex.get_ticker_info = AsyncMock(return_value={"quoteVolume": volume})
    ex.cfg = {"data": {"min_daily_volume_usd": 20_000_000}}
    return ex


def _patch_all_clean():
    """
    Crea un contexto donde TODOS los checks pasan limpios.
    Cada test luego override la dependencia especifica que quiere fallar.

    Devuelve un dict con los patchers para flexibilidad.
    """
    return {
        "fp_is_frozen": patch(
            "src.execution.risk.risk_checks.fp.is_frozen",
            new=AsyncMock(return_value=False),
        ),
        "count_open": patch(
            "src.execution.risk.risk_checks._count_open_positions",
            new=AsyncMock(return_value=0),
        ),
        "has_open": patch(
            "src.execution.risk.risk_checks._has_open_position",
            new=AsyncMock(return_value=False),
        ),
        "daily_dd": patch(
            "src.execution.risk.risk_checks._get_daily_drawdown",
            new=AsyncMock(return_value=0.0),
        ),
        "total_dd": patch(
            "src.execution.risk.risk_checks._get_total_drawdown",
            new=AsyncMock(return_value=0.0),
        ),
    }


# -- Happy path --------------------------------------------------------------

@pytest.mark.asyncio
async def test_happy_path_devuelve_true_ok():
    """Con todos los checks limpios, can_open_trade devuelve (True, 'OK')."""
    cb = _mock_cb(active=False)
    ex = _mock_executor()
    patches = _patch_all_clean()
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            symbol="BTC/USDT:USDT",
            equity=1000.0,
            cb=cb,
            max_open_positions=2,
            max_daily_drawdown_pct=8.0,
            max_total_drawdown_pct=18.0,
            executor=ex,
        )
    assert allowed is True
    assert reason == "OK"


# -- Check 1: Circuit breaker -----------------------------------------------

@pytest.mark.asyncio
async def test_bloquea_si_circuit_breaker_activo():
    """Si CB activo, devuelve (False, msg) sin chequear nada mas."""
    cb = _mock_cb(active=True, msg="Circuit breaker active until 2026-05-28")
    ex = _mock_executor()
    patches = _patch_all_clean()
    with patches["fp_is_frozen"] as p_fr, patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=ex,
        )

    assert allowed is False
    assert "Circuit breaker" in reason
    # Importante: si CB bloqueo, NO debe haber chequeado nada mas
    p_fr.new.assert_not_called()


# -- Check 2: Pair freeze ---------------------------------------------------

@pytest.mark.asyncio
async def test_bloquea_si_par_freezeado():
    cb = _mock_cb()
    ex = _mock_executor()
    patches = _patch_all_clean()
    # Override: el par esta freezeado
    patches["fp_is_frozen"] = patch(
        "src.execution.risk.risk_checks.fp.is_frozen",
        new=AsyncMock(return_value=True),
    )
    with patches["fp_is_frozen"], patches["count_open"] as p_cnt, \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "CRV/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=ex,
        )

    assert allowed is False
    assert "frozen" in reason.lower()
    # No debe haber chequeado slots (etapa posterior)
    p_cnt.new.assert_not_called()


# -- Check 3: Max positions -------------------------------------------------

@pytest.mark.asyncio
async def test_bloquea_si_slots_llenos():
    cb = _mock_cb()
    ex = _mock_executor()
    patches = _patch_all_clean()
    # Override: 2 trades abiertos, max_open_positions=2
    patches["count_open"] = patch(
        "src.execution.risk.risk_checks._count_open_positions",
        new=AsyncMock(return_value=2),
    )
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"] as p_dup, patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, max_open_positions=2,
            max_daily_drawdown_pct=8.0, max_total_drawdown_pct=18.0,
            executor=ex,
        )

    assert allowed is False
    assert "Max positions" in reason
    p_dup.new.assert_not_called()


@pytest.mark.asyncio
async def test_permite_si_slots_disponibles():
    """1 trade abierto y max=2 → puede abrir 1 mas."""
    cb = _mock_cb()
    ex = _mock_executor()
    patches = _patch_all_clean()
    patches["count_open"] = patch(
        "src.execution.risk.risk_checks._count_open_positions",
        new=AsyncMock(return_value=1),
    )
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=ex,
        )

    assert allowed is True


# -- Check 4: Posicion duplicada --------------------------------------------

@pytest.mark.asyncio
async def test_bloquea_si_ya_hay_posicion_en_el_simbolo():
    """Solo 1 posicion por symbol — no se puede acumular."""
    cb = _mock_cb()
    ex = _mock_executor()
    patches = _patch_all_clean()
    patches["has_open"] = patch(
        "src.execution.risk.risk_checks._has_open_position",
        new=AsyncMock(return_value=True),
    )
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=ex,
        )

    assert allowed is False
    assert "BTC/USDT:USDT" in reason
    assert "Already" in reason or "already" in reason


# -- Check 5: Liquidez ------------------------------------------------------

@pytest.mark.asyncio
async def test_bloquea_si_liquidez_insuficiente():
    """Volumen 24h < threshold (20M) bloquea."""
    cb = _mock_cb()
    ex = _mock_executor(volume=5_000_000)  # solo 5M, threshold 20M
    patches = _patch_all_clean()
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"] as p_dd, patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "RARE/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=ex,
        )

    assert allowed is False
    assert "volume" in reason.lower() or "5." in reason
    # No debe haber llegado al chequeo de DD
    p_dd.new.assert_not_called()


@pytest.mark.asyncio
async def test_permite_si_liquidez_suficiente():
    cb = _mock_cb()
    ex = _mock_executor(volume=100_000_000)  # 100M, supera threshold
    patches = _patch_all_clean()
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=ex,
        )

    assert allowed is True


@pytest.mark.asyncio
async def test_sin_executor_skipea_chequeo_liquidez():
    """Si executor=None (caso tests), el chequeo de liquidez se saltea."""
    cb = _mock_cb()
    patches = _patch_all_clean()
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=None,
        )

    assert allowed is True


# -- Check 6: Daily drawdown ------------------------------------------------

@pytest.mark.asyncio
async def test_bloquea_si_daily_dd_excede_threshold():
    """Daily DD >= max → bloquea Y dispara circuit breaker."""
    cb = _mock_cb()
    ex = _mock_executor()
    patches = _patch_all_clean()
    patches["daily_dd"] = patch(
        "src.execution.risk.risk_checks._get_daily_drawdown",
        new=AsyncMock(return_value=10.0),  # 10% > threshold 8%
    )
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, 2,
            max_daily_drawdown_pct=8.0, max_total_drawdown_pct=18.0,
            executor=ex,
        )

    assert allowed is False
    assert "Daily" in reason
    # Y debe haberse disparado el CB
    cb.trigger.assert_called_once()


@pytest.mark.asyncio
async def test_permite_si_daily_dd_bajo_threshold():
    cb = _mock_cb()
    ex = _mock_executor()
    patches = _patch_all_clean()
    patches["daily_dd"] = patch(
        "src.execution.risk.risk_checks._get_daily_drawdown",
        new=AsyncMock(return_value=5.0),  # 5% < threshold 8%
    )
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=ex,
        )

    assert allowed is True
    cb.trigger.assert_not_called()


# -- Check 7: Total drawdown ------------------------------------------------

@pytest.mark.asyncio
async def test_bloquea_si_total_dd_excede_threshold():
    cb = _mock_cb()
    ex = _mock_executor()
    patches = _patch_all_clean()
    patches["total_dd"] = patch(
        "src.execution.risk.risk_checks._get_total_drawdown",
        new=AsyncMock(return_value=20.0),  # 20% > threshold 18%
    )
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, 2,
            max_daily_drawdown_pct=8.0, max_total_drawdown_pct=18.0,
            executor=ex,
        )

    assert allowed is False
    assert "Total" in reason
    cb.trigger.assert_called_once()


# -- Orden de los chequeos --------------------------------------------------

@pytest.mark.asyncio
async def test_cb_tiene_prioridad_sobre_par_freezeado():
    """Si CB activo Y par freezeado, gana CB (es el primer check).
    El reason devuelto debe ser el msg del CB, no el de frozen pair."""
    cb_msg = "Circuit breaker active until 2026-05-28"
    cb = _mock_cb(active=True, msg=cb_msg)
    ex = _mock_executor()
    patches = _patch_all_clean()
    patches["fp_is_frozen"] = patch(
        "src.execution.risk.risk_checks.fp.is_frozen",
        new=AsyncMock(return_value=True),
    )
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "BTC/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=ex,
        )

    assert allowed is False
    assert reason == cb_msg  # exactamente el mensaje del CB
    assert "frozen" not in reason.lower()


@pytest.mark.asyncio
async def test_par_freezeado_tiene_prioridad_sobre_slots_llenos():
    """Par freezeado bloquea antes de chequear slots (es check 2 vs 3)."""
    cb = _mock_cb()
    ex = _mock_executor()
    patches = _patch_all_clean()
    patches["fp_is_frozen"] = patch(
        "src.execution.risk.risk_checks.fp.is_frozen",
        new=AsyncMock(return_value=True),
    )
    patches["count_open"] = patch(
        "src.execution.risk.risk_checks._count_open_positions",
        new=AsyncMock(return_value=99),  # slots llenos
    )
    with patches["fp_is_frozen"], patches["count_open"], \
         patches["has_open"], patches["daily_dd"], patches["total_dd"]:
        allowed, reason = await can_open_trade(
            "CRV/USDT:USDT", 1000.0, cb, 2, 8.0, 18.0, executor=ex,
        )

    assert allowed is False
    # El mensaje debe ser de frozen, no de max positions
    assert "frozen" in reason.lower()
