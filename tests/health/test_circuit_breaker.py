"""
Tests del circuit breaker — el freno de emergencia del bot.

Por que existe:
El circuit breaker es la ULTIMA linea de defensa antes de operar en condiciones
catastroficas. Si falla silenciosamente, el bot puede seguir abriendo trades
cuando el drawdown ya supero el threshold. Estos tests cubren:

1. Estado inicial (no activo).
2. trigger() activa correctamente y persiste a DB.
3. is_active() respeta el cooldown.
4. is_active() auto-desactiva al expirar y limpia DB.
5. init_from_db() restaura el estado al reiniciar el bot.
6. init_from_db() limpia estado expirado.
7. Llamadas a trigger() multiples no duplican rows en DB.

Estrategia: mockear `src.db` completamente. NO toca DB real.
"""

from datetime import datetime, timedelta, timezone, UTC
from unittest.mock import AsyncMock, patch

import pytest

from src.execution.risk.circuit_breaker import CircuitBreaker


# -- Helpers -----------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(UTC)


# -- Estado inicial ----------------------------------------------------------

@pytest.mark.asyncio
async def test_circuit_breaker_inicia_inactivo():
    """Al construir un CB nuevo, no esta activo y is_active() devuelve (False, None)."""
    cb = CircuitBreaker(cooldown_hours=24)
    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.execute = AsyncMock()
        active, msg = await cb.is_active()
    assert active is False
    assert msg is None


# -- trigger() --------------------------------------------------------------

@pytest.mark.asyncio
async def test_trigger_setea_until_y_persiste_en_db():
    """trigger() setea _until = now + cooldown y hace INSERT en circuit_breaker_state."""
    cb = CircuitBreaker(cooldown_hours=24)
    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.execute = AsyncMock()

        before = _now()
        await cb.trigger("drawdown 9%")
        after = _now()

    # _until cae dentro de la ventana [now + 24h, now + 24h + 1ms]
    expected_min = before + timedelta(hours=24)
    expected_max = after + timedelta(hours=24)
    assert expected_min <= cb._until <= expected_max

    # Verificamos que se llamo execute con DELETE y luego INSERT
    assert mock_db.execute.call_count == 2
    delete_call = mock_db.execute.call_args_list[0]
    insert_call = mock_db.execute.call_args_list[1]
    assert "DELETE" in delete_call.args[0].upper()
    assert "INSERT" in insert_call.args[0].upper()
    # El reason llega como parametro
    assert insert_call.args[1][1] == "drawdown 9%"


@pytest.mark.asyncio
async def test_trigger_multiple_no_acumula_rows():
    """Llamar trigger() dos veces hace DELETE primero, asi no hay duplicados."""
    cb = CircuitBreaker(cooldown_hours=24)
    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.execute = AsyncMock()

        await cb.trigger("razon 1")
        await cb.trigger("razon 2")

    # Cada trigger() hace DELETE + INSERT = 2 execute. Dos triggers = 4 execute.
    assert mock_db.execute.call_count == 4
    # Cada par de llamadas debe ser DELETE seguido de INSERT
    sql_calls = [call.args[0].upper() for call in mock_db.execute.call_args_list]
    assert "DELETE" in sql_calls[0]
    assert "INSERT" in sql_calls[1]
    assert "DELETE" in sql_calls[2]
    assert "INSERT" in sql_calls[3]


# -- is_active() ------------------------------------------------------------

@pytest.mark.asyncio
async def test_is_active_devuelve_true_mientras_no_expira():
    """Si _until es futuro, is_active() devuelve (True, mensaje)."""
    cb = CircuitBreaker(cooldown_hours=24)
    cb._until = _now() + timedelta(hours=12)

    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.execute = AsyncMock()
        active, msg = await cb.is_active()

    assert active is True
    assert msg is not None
    assert "until" in msg.lower()
    # NO debe haber hecho DELETE (todavia esta vivo)
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_is_active_auto_desactiva_al_expirar():
    """Si _until ya paso, is_active() lo limpia y devuelve (False, None)."""
    cb = CircuitBreaker(cooldown_hours=24)
    cb._until = _now() - timedelta(hours=1)  # ya expiro

    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.execute = AsyncMock()
        active, msg = await cb.is_active()

    assert active is False
    assert msg is None
    assert cb._until is None  # se limpio en memoria
    # Y se llamo DELETE en la DB
    mock_db.execute.assert_called_once()
    assert "DELETE" in mock_db.execute.call_args.args[0].upper()


@pytest.mark.asyncio
async def test_is_active_en_boundary_exacto():
    """Si _until == now (boundary exacto), el codigo usa `now >= self._until`,
    entonces es considerado expirado y se limpia."""
    cb = CircuitBreaker(cooldown_hours=24)
    # Seteamos _until al pasado por 1us para garantizar `now >= _until`.
    cb._until = _now() - timedelta(microseconds=1)

    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.execute = AsyncMock()
        active, _ = await cb.is_active()

    assert active is False


# -- init_from_db() ---------------------------------------------------------

@pytest.mark.asyncio
async def test_init_from_db_sin_registro_no_hace_nada():
    """Si la tabla esta vacia, init_from_db() deja el CB inactivo."""
    cb = CircuitBreaker(cooldown_hours=24)
    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value=None)
        mock_db.execute = AsyncMock()

        await cb.init_from_db()

    assert cb._until is None
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_init_from_db_restaura_estado_vigente():
    """Si hay un registro vigente, init_from_db() lo carga a _until."""
    cb = CircuitBreaker(cooldown_hours=24)
    future = _now() + timedelta(hours=10)
    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={
            "active_until": future,
            "reason": "drawdown 12%",
        })
        mock_db.execute = AsyncMock()

        await cb.init_from_db()

    assert cb._until == future
    # NO debe haber hecho DELETE, esta vigente
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_init_from_db_limpia_estado_expirado():
    """Si el registro ya expiro, init_from_db() lo borra y deja CB inactivo."""
    cb = CircuitBreaker(cooldown_hours=24)
    past = _now() - timedelta(hours=1)
    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={
            "active_until": past,
            "reason": "drawdown viejo",
        })
        mock_db.execute = AsyncMock()

        await cb.init_from_db()

    assert cb._until is None
    mock_db.execute.assert_called_once()
    assert "DELETE" in mock_db.execute.call_args.args[0].upper()


@pytest.mark.asyncio
async def test_init_from_db_con_active_until_None_no_rompe():
    """Edge case: si el row existe pero active_until es NULL, no debe fallar."""
    cb = CircuitBreaker(cooldown_hours=24)
    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={
            "active_until": None,
            "reason": None,
        })
        mock_db.execute = AsyncMock()

        await cb.init_from_db()  # no debe levantar

    assert cb._until is None
    mock_db.execute.assert_not_called()


# -- Integracion entre trigger() e is_active() ------------------------------

@pytest.mark.asyncio
async def test_trigger_luego_is_active_devuelve_true():
    """Flow completo: trigger() activa, is_active() lo confirma."""
    cb = CircuitBreaker(cooldown_hours=24)
    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.execute = AsyncMock()

        await cb.trigger("test")
        active, msg = await cb.is_active()

    assert active is True
    assert msg is not None


@pytest.mark.asyncio
async def test_cooldown_corto_expira_correctamente():
    """CB con cooldown muy chico (0.0001h ~ 0.36s) debe poder expirar."""
    cb = CircuitBreaker(cooldown_hours=0.0001)  # ~0.36 segundos
    with patch("src.execution.risk.circuit_breaker.db") as mock_db:
        mock_db.execute = AsyncMock()

        await cb.trigger("test corto")
        # Forzamos _until al pasado
        cb._until = _now() - timedelta(seconds=1)
        active, _ = await cb.is_active()

    assert active is False
