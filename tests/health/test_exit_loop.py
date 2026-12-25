"""
Tests del exit loop — el lazo que cierra posiciones y libera capital.

## Por qué existe este archivo (09/09/2026)

`exit_loop.py` era uno de los 12 módulos de `src/` sin un solo test propio, y es
el que **maneja plata**: decide cuándo se cierra una posición, registra el
resultado en el portafolio, dispara el freeze de un par tras una racha de stop
loss, y es el que obedece el apagado limpio.

Un refactor podía romper cualquiera de esas cuatro cosas y la suite pasaba en
verde. Eso no es una hipótesis: el proyecto ya tuvo un `status.py` roto que nadie
notó hasta ejecutarlo, y un collector caído 42 días.

Se mockea `src.db` y el executor, igual que el resto de la suite. Los tests son
deterministas y no tocan red ni base de datos.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.loops.exit_loop import exit_cycle


# ------------------------------------------------------------- andamiaje ----

def _cfg(max_open=3):
    return {
        "risk": {"max_open_positions": max_open},
        "fees": {"taker_pct": 0.05, "slippage_pct": 0.02},
    }


def _signal_cfg():
    return {"funding_rate": {"max_hold_hours": 48, "min_hold_hours": 8}}


def _executor(open_trades=None, closed=None):
    ex = MagicMock()
    ex.get_open_trades = AsyncMock(return_value=open_trades or [])
    ex.check_exits = AsyncMock(return_value=closed or [])
    ex.open_position = AsyncMock(return_value={"id": 1})
    return ex


def _portfolio(equity=1000.0):
    p = MagicMock()
    p.record_trade_close = AsyncMock()
    p.get_equity = AsyncMock(return_value=equity)
    return p


def _risk(frozen=False):
    r = MagicMock()
    r.check_and_freeze_pair = AsyncMock(return_value=frozen)
    r.can_open_trade = AsyncMock(return_value=(False, "sin motivo"))
    return r


@pytest.fixture(autouse=True)
def _sin_stop_file():
    """Por defecto NO hay pedido de apagado; cada test lo activa si lo necesita."""
    with patch("src.loops.exit_loop.is_graceful_stop_requested", return_value=False):
        yield


# ------------------------------------------------- cierre y contabilidad ----

@pytest.mark.asyncio
async def test_un_trade_cerrado_se_registra_en_el_portafolio():
    """
    El PnL tiene que llegar al portafolio con el stake correcto.

    Si esto se rompe, el equity del bot se despega del real en silencio — que es
    exactamente lo que le pasó al carry, donde el equity mostrado (+$3,86) no
    tenía nada que ver con el real (+$0,03) después de 30 reinicios.
    """
    cerrado = {"symbol": "BTC/USDT:USDT", "stake_usd": 300.0, "pnl_usd": 12.5,
               "exit_reason": "take_profit"}
    ex = _executor(open_trades=[{"id": 1}], closed=[cerrado])
    pf = _portfolio()

    await exit_cycle(_cfg(), _signal_cfg(), ex, _risk(), pf,
                     cached_signals=[], notifier=None, stop_event=asyncio.Event())

    pf.record_trade_close.assert_awaited_once_with(300.0, 12.5)


@pytest.mark.asyncio
async def test_trade_sin_pnl_no_se_registra():
    """Un cierre a medio camino (sin pnl_usd) no puede ensuciar la contabilidad."""
    ex = _executor(open_trades=[{"id": 1}],
                   closed=[{"symbol": "ETH/USDT:USDT", "exit_reason": "time_exit"}])
    pf = _portfolio()

    await exit_cycle(_cfg(), _signal_cfg(), ex, _risk(), pf,
                     cached_signals=[], notifier=None, stop_event=asyncio.Event())

    pf.record_trade_close.assert_not_awaited()


@pytest.mark.asyncio
async def test_un_stop_loss_consulta_el_freeze_del_par():
    """El freeze es el corta-fuego contra un ARIA: tiene que evaluarse en cada SL."""
    cerrado = {"symbol": "CRV/USDT:USDT", "stake_usd": 100.0, "pnl_usd": -1.5,
               "exit_reason": "stop_loss"}
    ex = _executor(open_trades=[{"id": 1}], closed=[cerrado])
    risk = _risk(frozen=False)

    await exit_cycle(_cfg(), _signal_cfg(), ex, risk, _portfolio(),
                     cached_signals=[], notifier=None, stop_event=asyncio.Event())

    risk.check_and_freeze_pair.assert_awaited_once_with("CRV/USDT:USDT", "stop_loss")


@pytest.mark.asyncio
async def test_si_el_par_se_congela_avisa_por_telegram():
    cerrado = {"symbol": "AAVE/USDT:USDT", "stake_usd": 100.0, "pnl_usd": -1.5,
               "exit_reason": "stop_loss"}
    ex = _executor(open_trades=[{"id": 1}], closed=[cerrado])
    notifier = MagicMock()
    notifier.notify_pair_frozen = AsyncMock()

    await exit_cycle(_cfg(), _signal_cfg(), ex, _risk(frozen=True), _portfolio(),
                     cached_signals=[], notifier=notifier, stop_event=asyncio.Event())

    notifier.notify_pair_frozen.assert_awaited_once()


@pytest.mark.asyncio
async def test_telegram_caido_no_frena_el_ciclo():
    """
    Un fallo de Telegram no puede tumbar el lazo que gestiona posiciones.

    Es la lección del collector zombie aplicada acá: el aviso es accesorio, la
    gestión del dinero no. Si el notificador explota, se loguea y se sigue.
    """
    cerrado = {"symbol": "XRP/USDT:USDT", "stake_usd": 100.0, "pnl_usd": -1.5,
               "exit_reason": "stop_loss"}
    ex = _executor(open_trades=[{"id": 1}], closed=[cerrado])
    notifier = MagicMock()
    notifier.notify_pair_frozen = AsyncMock(side_effect=RuntimeError("telegram caido"))
    pf = _portfolio()

    await exit_cycle(_cfg(), _signal_cfg(), ex, _risk(frozen=True), pf,
                     cached_signals=[], notifier=notifier, stop_event=asyncio.Event())

    pf.record_trade_close.assert_awaited_once()   # la plata se registró igual


# --------------------------------------------------------- apagado limpio ---

@pytest.mark.asyncio
async def test_stop_pedido_y_sin_posiciones_apaga_el_bot():
    ex = _executor(open_trades=[])
    stop = asyncio.Event()

    with patch("src.loops.exit_loop.is_graceful_stop_requested", return_value=True):
        await exit_cycle(_cfg(), _signal_cfg(), ex, _risk(), _portfolio(),
                         cached_signals=[{"symbol": "BTC/USDT:USDT"}],
                         notifier=None, stop_event=stop)

    assert stop.is_set(), "con STOP y cero posiciones el bot tiene que apagarse"


@pytest.mark.asyncio
async def test_stop_pedido_con_posiciones_abiertas_espera_sin_abrir_nuevas():
    """
    La semántica del apagado limpio: no abrir más, dejar cerrar lo que hay.

    Si esto se rompiera al revés (apagar con posiciones abiertas), en live real
    quedarían posiciones sin nadie vigilando su stop loss.
    """
    ex = _executor(open_trades=[{"id": 1, "symbol": "BTC/USDT:USDT"}])
    risk = _risk()
    stop = asyncio.Event()

    with patch("src.loops.exit_loop.is_graceful_stop_requested", return_value=True):
        await exit_cycle(_cfg(), _signal_cfg(), ex, risk, _portfolio(),
                         cached_signals=[{"symbol": "ETH/USDT:USDT"}],
                         notifier=None, stop_event=stop)

    assert not stop.is_set(), "no puede apagarse con una posición viva"
    risk.can_open_trade.assert_not_awaited()      # y no evaluó abrir nada


# ------------------------------------------------------ apertura de slots ---

@pytest.mark.asyncio
async def test_sin_senales_cacheadas_no_intenta_abrir():
    ex = _executor()
    risk = _risk()

    await exit_cycle(_cfg(), _signal_cfg(), ex, risk, _portfolio(),
                     cached_signals=[], notifier=None, stop_event=asyncio.Event())

    risk.can_open_trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_con_los_slots_llenos_no_intenta_abrir():
    """Con max_open_positions=1 y una posición viva no queda lugar."""
    ex = _executor(open_trades=[{"id": 1, "symbol": "BTC/USDT:USDT"}])
    risk = _risk()

    await exit_cycle(_cfg(max_open=1), _signal_cfg(), ex, risk, _portfolio(),
                     cached_signals=[{"symbol": "ETH/USDT:USDT"}],
                     notifier=None, stop_event=asyncio.Event())

    risk.can_open_trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_modo_recolector_max_posiciones_cero_nunca_abre():
    """
    `max_open_positions: 0` es el modo recolector: junta datos, no opera.

    Está puesto en producción desde el 11/06/2026 y es lo único que impide que
    la estrategia de funding —cuyo PF honesto es 0,85— vuelva a operar sola.
    """
    ex = _executor(open_trades=[])
    risk = _risk()

    await exit_cycle(_cfg(max_open=0), _signal_cfg(), ex, risk, _portfolio(),
                     cached_signals=[{"symbol": "BTC/USDT:USDT", "strength": 9.9}],
                     notifier=None, stop_event=asyncio.Event())

    risk.can_open_trade.assert_not_awaited()


@pytest.mark.asyncio
async def test_los_holds_del_config_llegan_al_executor():
    """max_hold y min_hold salen del sweep: si no llegan, el bot opera otra cosa."""
    ex = _executor(open_trades=[{"id": 1}])

    await exit_cycle(_cfg(), _signal_cfg(), ex, _risk(), _portfolio(),
                     cached_signals=[], notifier=None, stop_event=asyncio.Event())

    ex.check_exits.assert_awaited_once()
    kwargs = ex.check_exits.await_args.kwargs
    assert kwargs["max_hold_hours"] == 48
    assert kwargs["min_hold_hours"] == 8
