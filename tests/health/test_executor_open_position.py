"""
Tests de Executor.open_position — la funcion que abre trades.

Por que existe:
El bug del leverage descubierto el 27/05/2026 fue posible porque NO habia tests
directos del calculo de quantity, fees y PnL. Si vuelve a aparecer cualquier
multiplicador (leverage o similar) o cambia la formula de SL/TP, sin estos
tests pasa desapercibido.

Cubre (PAPER MODE — que es el unico en uso hoy):
- Rechazo de stake invalido (<=0).
- Rechazo de stake > equity (hard cap defensivo).
- Rechazo si no hay precio disponible.
- Calculo correcto de quantity = stake / price (sin leverage).
- Calculo correcto de SL/TP para LONG.
- Calculo correcto de SL/TP para SHORT.
- Calculo de fees sobre stake (no notional, porque leverage=1).
- Stake guardado en metadata JSON para que get_open_trades lo lea.

Estrategia: instanciar Executor con cfg minimo, mockear DB y get_current_price.
"""

import json
from unittest.mock import AsyncMock, patch

import pytest

from src.execution.executor import Executor


# -- Helpers -----------------------------------------------------------------

def _cfg_paper() -> dict:
    """Config minimo para Executor en paper mode."""
    return {
        "paper_trading": {"enabled": True, "initial_balance": 1000.0},
        "exchange": {"name": "binance", "futures": True},
        "fees": {"maker_pct": 0.02, "taker_pct": 0.04, "slippage_pct": 0.02},
        "data": {"min_daily_volume_usd": 20_000_000},
    }


def _make_executor() -> Executor:
    """Construye un Executor en paper mode (sin notifier)."""
    return Executor(_cfg_paper(), notifier=None)


# -- Rechazos defensivos -----------------------------------------------------

@pytest.mark.asyncio
async def test_rechaza_stake_cero():
    """stake_usd <= 0 → retorna None sin tocar nada."""
    ex = _make_executor()
    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        result = await ex.open_position("BTC/USDT:USDT", "LONG", stake_usd=0)
    assert result is None
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_rechaza_stake_negativo():
    ex = _make_executor()
    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        result = await ex.open_position("BTC/USDT:USDT", "LONG", stake_usd=-500)
    assert result is None
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_rechaza_si_stake_excede_equity():
    """Hard cap: si stake > equity_usd, rechaza (defensive guard)."""
    ex = _make_executor()
    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        result = await ex.open_position(
            "BTC/USDT:USDT", "LONG", stake_usd=2000, equity_usd=1000,
        )
    assert result is None
    mock_db.execute.assert_not_called()


@pytest.mark.asyncio
async def test_acepta_si_stake_igual_a_equity():
    """Boundary: stake == equity es permitido (la guardia es `>`, no `>=`)."""
    ex = _make_executor()
    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})
        mock_db.execute = AsyncMock()
        result = await ex.open_position(
            "BTC/USDT:USDT", "LONG", stake_usd=1000, equity_usd=1000,
        )
    assert result is not None
    assert result["stake_usd"] == 1000


@pytest.mark.asyncio
async def test_rechaza_si_no_hay_precio():
    """Si get_current_price devuelve None, rechaza."""
    ex = _make_executor()
    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=None)), \
         patch("src.execution.executor.db") as mock_db:
        result = await ex.open_position("BTC/USDT:USDT", "LONG", stake_usd=500)
    assert result is None
    mock_db.execute.assert_not_called()


# -- Calculo de quantity -----------------------------------------------------

@pytest.mark.asyncio
async def test_quantity_es_stake_dividido_por_precio_sin_leverage():
    """quantity = stake / price. NO debe haber leverage multiplicando.

    Este test es la guardia explicita contra la reintroduccion del bug del
    leverage descubierto el 27/05/2026. Si alguien agrega un multiplicador
    aca, este test detecta y falla.
    """
    ex = _make_executor()
    price = 50_000.0  # BTC en 50k
    stake = 500.0
    expected_quantity = stake / price  # 0.01 BTC

    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=price)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})
        mock_db.execute = AsyncMock()

        result = await ex.open_position("BTC/USDT:USDT", "LONG", stake_usd=stake)

    assert result is not None
    assert result["quantity"] == pytest.approx(expected_quantity, rel=1e-9)
    # Verificacion explicita: notional == stake (no debe haber leverage)
    assert result["quantity"] * price == pytest.approx(stake, rel=1e-9)


# -- SL/TP para LONG ---------------------------------------------------------

@pytest.mark.asyncio
async def test_long_sl_es_precio_menos_pct():
    """LONG SL = entry × (1 - sl_pct/100). SL queda DEBAJO del entry."""
    ex = _make_executor()
    price = 100.0

    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=price)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})
        mock_db.execute = AsyncMock()

        result = await ex.open_position(
            "BTC/USDT:USDT", "LONG", stake_usd=500,
            stop_loss_pct=1.5, take_profit_pct=8.0,
        )

    assert result["stop_loss"] == pytest.approx(100 * (1 - 0.015))  # 98.5
    assert result["take_profit"] == pytest.approx(100 * (1 + 0.08))  # 108.0


# -- SL/TP para SHORT --------------------------------------------------------

@pytest.mark.asyncio
async def test_short_sl_es_precio_mas_pct():
    """SHORT SL = entry × (1 + sl_pct/100). SL queda ARRIBA del entry."""
    ex = _make_executor()
    price = 100.0

    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=price)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})
        mock_db.execute = AsyncMock()

        result = await ex.open_position(
            "BTC/USDT:USDT", "SHORT", stake_usd=500,
            stop_loss_pct=1.5, take_profit_pct=8.0,
        )

    assert result["stop_loss"] == pytest.approx(100 * (1 + 0.015))  # 101.5
    assert result["take_profit"] == pytest.approx(100 * (1 - 0.08))  # 92.0


@pytest.mark.asyncio
async def test_sl_tp_simetricos_entre_long_y_short():
    """Sanity: para un mismo precio y SL/TP pcts, LONG y SHORT son simetricos."""
    ex = _make_executor()
    price = 200.0

    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=price)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})
        mock_db.execute = AsyncMock()

        long_res = await ex.open_position(
            "BTC/USDT:USDT", "LONG", stake_usd=500,
            stop_loss_pct=2.0, take_profit_pct=4.0,
        )
        short_res = await ex.open_position(
            "BTC/USDT:USDT", "SHORT", stake_usd=500,
            stop_loss_pct=2.0, take_profit_pct=4.0,
        )

    # SL del LONG (debajo) es el reflejo del SL del SHORT (arriba)
    assert (price - long_res["stop_loss"]) == pytest.approx(short_res["stop_loss"] - price)
    # Idem TP
    assert (long_res["take_profit"] - price) == pytest.approx(price - short_res["take_profit"])


# -- Fees --------------------------------------------------------------------

@pytest.mark.asyncio
async def test_entry_fee_calculado_sobre_stake_no_notional():
    """Con leverage=1 (eliminado), stake == notional, asi que fee = stake * fee_pct.

    Si alguien reintroduce leverage > 1, el fee deberia calcularse sobre notional
    (porque Binance cobra sobre notional). Este test fijaria el comportamiento
    actual y detectaria cualquier cambio.
    """
    ex = _make_executor()
    stake = 500.0
    expected_fee_pct = (0.04 + 0.02) / 100  # taker + slippage = 0.06%
    expected_fee = stake * expected_fee_pct  # 0.30

    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})
        mock_db.execute = AsyncMock()

        result = await ex.open_position("BTC/USDT:USDT", "LONG", stake_usd=stake)

    assert result["entry_fee"] == pytest.approx(expected_fee)


# -- Persistencia ------------------------------------------------------------

@pytest.mark.asyncio
async def test_stake_se_guarda_en_metadata_json():
    """El stake_usd debe quedar en metadata para que get_open_trades lo lea.
    Esto es lo que arreglo el bug #7 del 27/05/2026."""
    ex = _make_executor()

    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 42})
        mock_db.execute = AsyncMock()

        await ex.open_position("BTC/USDT:USDT", "LONG", stake_usd=500)

    # La primera llamada a fetch_one es el INSERT con RETURNING id
    insert_call = mock_db.fetch_one.call_args
    params = insert_call.args[1]
    # El ultimo parametro es el metadata JSON
    metadata_str = params[-1]
    metadata = json.loads(metadata_str)
    assert metadata["stake_usd"] == 500.0


@pytest.mark.asyncio
async def test_trade_devuelto_tiene_id_de_db():
    """open_position devuelve el trade con el id asignado por la DB."""
    ex = _make_executor()
    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 999})
        mock_db.execute = AsyncMock()

        result = await ex.open_position("BTC/USDT:USDT", "LONG", stake_usd=500)

    assert result["id"] == 999


@pytest.mark.asyncio
async def test_signal_id_marca_acted_on_en_db():
    """Si se pasa signal_id, debe hacer UPDATE en signals para marcar acted_on=TRUE."""
    ex = _make_executor()
    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})
        mock_db.execute = AsyncMock()

        await ex.open_position(
            "BTC/USDT:USDT", "LONG", stake_usd=500, signal_id=77,
        )

    # Debe haberse llamado UPDATE signals con id=77
    update_calls = [c for c in mock_db.execute.call_args_list
                    if "UPDATE signals" in c.args[0]]
    assert len(update_calls) == 1
    assert update_calls[0].args[1] == (77,)


@pytest.mark.asyncio
async def test_sin_signal_id_no_actualiza_signals():
    """Si signal_id es None, no hace UPDATE en signals."""
    ex = _make_executor()
    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})
        mock_db.execute = AsyncMock()

        await ex.open_position("BTC/USDT:USDT", "LONG", stake_usd=500)

    update_calls = [c for c in mock_db.execute.call_args_list
                    if "UPDATE signals" in c.args[0]]
    assert len(update_calls) == 0


# -- Paper mode marker -------------------------------------------------------

@pytest.mark.asyncio
async def test_paper_mode_es_paper_true():
    """En paper mode, is_paper=True en el trade."""
    ex = _make_executor()
    with patch.object(ex, "get_current_price", new=AsyncMock(return_value=100.0)), \
         patch("src.execution.executor.db") as mock_db:
        mock_db.fetch_one = AsyncMock(return_value={"id": 1})
        mock_db.execute = AsyncMock()

        result = await ex.open_position("BTC/USDT:USDT", "LONG", stake_usd=500)

    assert result["is_paper"] is True
