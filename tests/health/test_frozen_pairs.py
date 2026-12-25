"""
Tests del sistema de freeze de pares — el freno automatico tras SL consecutivos.

Por que existe:
El freeze de pares cumplio su trabajo en ARIA (14/04/2026) y CRV/AAVE (mayo 2026).
Sin tests, cualquier cambio en `check_and_freeze()` u `observe()` podria reintroducir
el problema original: que el bot siga abriendo trades en un par que esta sangrando.

Cubre:
- check_and_freeze() respeta el threshold de 5 SL consecutivos.
- check_and_freeze() respeta que la racha se rompe con TP o time_exit.
- check_and_freeze() no re-freezea pares ya freezeados.
- observe() respeta FREEZE_MIN_HOURS antes de descongelar.
- observe() descongela cuando precio + funding + volumen cumplen.
- observe() no descongela si alguna condicion falla.
- observe() emite alerta una sola vez tras 48h.
- is_frozen() lee correctamente.

Estrategia: mockear `src.db` y el executor.
"""

from datetime import datetime, timedelta, timezone, UTC
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.execution.risk import frozen_pairs as fp
from src.execution.risk.frozen_pairs import (
    CONSECUTIVE_SL_FREEZE,
    FREEZE_MIN_HOURS,
    FREEZE_ALERT_HOURS,
    UNFREEZE_PRICE_RECOVERY_PCT,
)


# -- Helpers -----------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(UTC)


def _sl_rows(n: int) -> list[dict]:
    """Devuelve n rows simulando exits 'stop_loss'."""
    return [{"exit_reason": "stop_loss"} for _ in range(n)]


@pytest.fixture(autouse=True)
def reset_alerted_set():
    """Limpia el set en memoria `_alerted_48h` entre tests. Sin esto, los tests
    se contaminan entre si porque comparten estado modulo."""
    fp._alerted_48h.clear()
    yield
    fp._alerted_48h.clear()


# -- check_and_freeze() -----------------------------------------------------

@pytest.mark.asyncio
async def test_check_and_freeze_no_freeza_si_exit_reason_no_es_sl():
    """check_and_freeze solo dispara con exit_reason='stop_loss'."""
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock()
        mock_db.fetch_one = AsyncMock()
        mock_db.execute = AsyncMock()

        result = await fp.check_and_freeze("BTC/USDT:USDT", "take_profit", True)

    assert result is False
    # Ni siquiera consulto la DB
    mock_db.fetch_all.assert_not_called()
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_check_and_freeze_no_freeza_si_menos_de_5_sl():
    """Si los ultimos exits del par son menos de 5, no se freezea."""
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=_sl_rows(4))  # solo 4 SL
        mock_db.fetch_one = AsyncMock()
        mock_db.execute = AsyncMock()

        result = await fp.check_and_freeze("BTC/USDT:USDT", "stop_loss", True)

    assert result is False
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_check_and_freeze_no_freeza_si_un_tp_rompe_la_racha():
    """Si entre los ultimos 5 exits hay un TP o time_exit, la racha se rompe."""
    rows = [
        {"exit_reason": "stop_loss"},
        {"exit_reason": "stop_loss"},
        {"exit_reason": "take_profit"},  # ← rompe la racha
        {"exit_reason": "stop_loss"},
        {"exit_reason": "stop_loss"},
    ]
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=rows)
        mock_db.fetch_one = AsyncMock()
        mock_db.execute = AsyncMock()

        result = await fp.check_and_freeze("BTC/USDT:USDT", "stop_loss", True)

    assert result is False
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_check_and_freeze_freeza_con_exactamente_5_sl():
    """Con 5 SL consecutivos sin nada en medio, freezea."""
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=_sl_rows(CONSECUTIVE_SL_FREEZE))
        # No existe freeze previo
        mock_db.fetch_one = AsyncMock(side_effect=[
            None,           # SELECT id FROM frozen_pairs (no existe)
            {"close": 1.5},  # SELECT close FROM candles
        ])
        mock_db.execute = AsyncMock()

        result = await fp.check_and_freeze("BTC/USDT:USDT", "stop_loss", True)

    assert result is True
    mock_db.execute.assert_called_once()
    insert_sql = mock_db.execute.call_args.args[0]
    assert "INSERT INTO frozen_pairs" in insert_sql
    # El precio del candle se uso como price_at_freeze y min_price
    params = mock_db.execute.call_args.args[1]
    assert 1.5 in params  # price_at_freeze
    # Verificamos que el reason incluye el numero de SL
    assert any(f"{CONSECUTIVE_SL_FREEZE} consecutive SL" in str(p) for p in params)


@pytest.mark.asyncio
async def test_check_and_freeze_no_re_freeza_si_ya_existe():
    """Si el par ya tiene un freeze activo, no inserta uno nuevo."""
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=_sl_rows(CONSECUTIVE_SL_FREEZE))
        mock_db.fetch_one = AsyncMock(return_value={"id": 99})  # YA freezeado
        mock_db.execute = AsyncMock()

        result = await fp.check_and_freeze("BTC/USDT:USDT", "stop_loss", True)

    assert result is False
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_check_and_freeze_freeza_aun_sin_candle_disponible():
    """Si no hay candle reciente, price_at_freeze queda None pero igual freezea."""
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=_sl_rows(CONSECUTIVE_SL_FREEZE))
        mock_db.fetch_one = AsyncMock(side_effect=[
            None,  # no existe freeze previo
            None,  # NO hay candle reciente
        ])
        mock_db.execute = AsyncMock()

        result = await fp.check_and_freeze("RARE/USDT:USDT", "stop_loss", True)

    assert result is True
    params = mock_db.execute.call_args.args[1]
    # price_at_freeze deberia ser None
    assert None in params


# -- is_frozen() ------------------------------------------------------------

@pytest.mark.asyncio
async def test_is_frozen_devuelve_true_si_hay_registro():
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})

        assert await fp.is_frozen("BTC/USDT:USDT") is True


@pytest.mark.asyncio
async def test_is_frozen_devuelve_false_si_no_hay():
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value=None)

        assert await fp.is_frozen("BTC/USDT:USDT") is False


# -- observe() --------------------------------------------------------------

def _frozen_row(symbol: str, hours_ago: float, min_price: float = 1.0,
                price_at_freeze: float = 1.0) -> dict:
    """Helper: construye un row de frozen_pairs simulando un freeze hace X horas."""
    return {
        "id": 1,
        "symbol": symbol,
        "frozen_at": _now() - timedelta(hours=hours_ago),
        "price_at_freeze": price_at_freeze,
        "min_price": min_price,
        "consecutive_sl": 5,
        "status": "frozen",
    }


def _mock_executor(volume: float = 50_000_000):
    """Executor mock con ticker que devuelve volumen configurable."""
    ex = MagicMock()
    ex.get_ticker_info = AsyncMock(return_value={"quoteVolume": volume})
    ex.cfg = {"data": {"min_daily_volume_usd": 20_000_000}}
    return ex


@pytest.mark.asyncio
async def test_observe_sin_freezeados_devuelve_lista_vacia():
    """Si no hay pares freezeados, observe() devuelve []."""
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=[])

        events = await fp.observe(_mock_executor())

    assert events == []


@pytest.mark.asyncio
async def test_observe_no_descongela_antes_de_freeze_min_hours():
    """Si el par lleva < FREEZE_MIN_HOURS freezeado, no se descongela
    aunque cumpla todas las condiciones."""
    pair = _frozen_row("BTC/USDT:USDT", hours_ago=FREEZE_MIN_HOURS - 1,
                        min_price=1.0)
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=[pair])
        mock_db.fetch_one = AsyncMock(side_effect=[
            {"close": 1.5},  # +50% recovery (super suficiente)
            {"global_percentile": 50},  # funding neutral
        ])
        mock_db.execute = AsyncMock()

        events = await fp.observe(_mock_executor())

    # No debe haber evento 'unfrozen'
    types = [e["type"] for e in events]
    assert "unfrozen" not in types


@pytest.mark.asyncio
async def test_observe_descongela_si_cumple_las_3_condiciones_post_24h():
    """Tras FREEZE_MIN_HOURS, si precio +10%, funding neutral y volumen OK,
    se descongela."""
    pair = _frozen_row("BTC/USDT:USDT", hours_ago=FREEZE_MIN_HOURS + 1,
                        min_price=1.0)
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=[pair])
        mock_db.fetch_one = AsyncMock(side_effect=[
            {"close": 1.11},  # +11% recovery (> threshold 10%)
            {"global_percentile": 50},  # funding neutral
        ])
        mock_db.execute = AsyncMock()

        events = await fp.observe(_mock_executor(volume=50_000_000))

    unfrozen_events = [e for e in events if e["type"] == "unfrozen"]
    assert len(unfrozen_events) == 1
    assert unfrozen_events[0]["symbol"] == "BTC/USDT:USDT"
    # Debe haberse hecho UPDATE en frozen_pairs
    update_calls = [c for c in mock_db.execute.call_args_list
                    if "UPDATE frozen_pairs" in c.args[0]]
    assert len(update_calls) == 1
    assert "released" in update_calls[0].args[0]


@pytest.mark.asyncio
async def test_observe_no_descongela_si_recovery_insuficiente():
    """Tras 24h+, si precio solo recupero 5% (< 10%), NO se descongela."""
    pair = _frozen_row("BTC/USDT:USDT", hours_ago=FREEZE_MIN_HOURS + 1,
                        min_price=1.0)
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=[pair])
        mock_db.fetch_one = AsyncMock(side_effect=[
            {"close": 1.05},  # +5% recovery (insuficiente)
            {"global_percentile": 50},
        ])
        mock_db.execute = AsyncMock()

        events = await fp.observe(_mock_executor())

    types = [e["type"] for e in events]
    assert "unfrozen" not in types


@pytest.mark.asyncio
async def test_observe_no_descongela_si_funding_fuera_de_neutral():
    """Si funding sigue extremo (percentil < 15 o > 85), no descongela."""
    pair = _frozen_row("BTC/USDT:USDT", hours_ago=FREEZE_MIN_HOURS + 1,
                        min_price=1.0)
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=[pair])
        mock_db.fetch_one = AsyncMock(side_effect=[
            {"close": 1.15},
            {"global_percentile": 8},  # funding aun extremo
        ])
        mock_db.execute = AsyncMock()

        events = await fp.observe(_mock_executor())

    types = [e["type"] for e in events]
    assert "unfrozen" not in types


@pytest.mark.asyncio
async def test_observe_no_descongela_si_volumen_bajo():
    """Si volumen 24h < threshold, no descongela aunque precio y funding OK."""
    pair = _frozen_row("BTC/USDT:USDT", hours_ago=FREEZE_MIN_HOURS + 1,
                        min_price=1.0)
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=[pair])
        mock_db.fetch_one = AsyncMock(side_effect=[
            {"close": 1.15},
            {"global_percentile": 50},
        ])
        mock_db.execute = AsyncMock()

        # Volumen muy bajo (1M, threshold es 20M)
        events = await fp.observe(_mock_executor(volume=1_000_000))

    types = [e["type"] for e in events]
    assert "unfrozen" not in types


@pytest.mark.asyncio
async def test_observe_actualiza_min_price_si_precio_cae_mas():
    """Si el precio actual es menor al min_price registrado, se actualiza."""
    pair = _frozen_row("BTC/USDT:USDT", hours_ago=1,
                        min_price=1.0, price_at_freeze=1.0)
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=[pair])
        mock_db.fetch_one = AsyncMock(side_effect=[
            {"close": 0.8},  # MENOR que min_price (1.0)
            {"global_percentile": 10},
        ])
        mock_db.execute = AsyncMock()

        await fp.observe(_mock_executor())

    # Debe haber UPDATE de min_price con 0.8
    update_calls = [c for c in mock_db.execute.call_args_list
                    if "UPDATE frozen_pairs" in c.args[0]
                    and "min_price" in c.args[0]]
    assert len(update_calls) == 1
    assert 0.8 in update_calls[0].args[1]


@pytest.mark.asyncio
async def test_observe_emite_alerta_una_sola_vez_tras_48h():
    """Despues de FREEZE_ALERT_HOURS sin descongelar, alerta UNA vez."""
    pair = _frozen_row("BTC/USDT:USDT", hours_ago=FREEZE_ALERT_HOURS + 1,
                        min_price=1.0)
    with patch("src.execution.risk.frozen_pairs.db") as mock_db:
        mock_db.fetch_all = AsyncMock(return_value=[pair])
        mock_db.fetch_one = AsyncMock(side_effect=[
            {"close": 1.02},  # poca recovery (no descongela)
            {"global_percentile": 10},  # funding extremo
            # Segunda observacion: mismas condiciones
            {"close": 1.02},
            {"global_percentile": 10},
        ])
        mock_db.execute = AsyncMock()

        # Primer call: debe emitir alerta
        events1 = await fp.observe(_mock_executor())
        alerts1 = [e for e in events1 if e["type"] == "alert"]
        assert len(alerts1) == 1

        # Segundo call: NO debe emitir otra alerta
        events2 = await fp.observe(_mock_executor())
        alerts2 = [e for e in events2 if e["type"] == "alert"]
        assert len(alerts2) == 0
