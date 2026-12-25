"""
Qué hace el bot cuando el mundo de afuera falla.

## La regla que ordena este archivo

**Mejor no operar que operar con basura.** Un ciclo salteado cuesta un día de
demora; una orden calculada sobre datos incompletos cuesta la orden, su costo, y
el costo de deshacerla.

El bot ya sabía esto para los datos viejos (`MAX_STALENESS_DAYS`: si las velas
están atrasadas más de 3 días, no opera). Lo que faltaba era aplicar el mismo
criterio a los precios del momento.

## El hallazgo que los originó (F1-E, medido el 10/09/2026)

`get_prices()` devuelve un diccionario y los símbolos que fallan simplemente no
entran. El ciclo solo cortaba si faltaban **todos**. Con uno faltando, el bot no
se equivocaba un poco: **se equivocaba al revés**.

Sobre una cartera de $2.200 (0,01 BTC + 0,5 ETH + $200 en efectivo), sin el
precio de ETH:

| | Con los dos | Falta ETH |
|---|---|---|
| Equity | $2.200 | $700 |
| Orden BTC | +$600 | −$150 |
| Orden ETH | −$400 | **+$350** |

Compraba más del activo que ya tenía, porque `current_weights` usa
`prices.get(s, 0.0)` y concluía que no lo tenía.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.trend import core
from src.trend.live import TrendExecutor
from src.trend.loop import trend_cycle
from src.trend.portfolio import TrendPortfolio

BTC = "BTC/USDT:USDT"
ETH = "ETH/USDT:USDT"
SIMBOLOS = [BTC, ETH]


def _cfg():
    return {"paper_trading": {"enabled": True, "initial_balance": 1000.0},
            "exchange": {"api_key": "", "api_secret": ""}}


def _historia_alcista():
    """Historia suficiente para la MA200, con tendencia hacia arriba."""
    n = core.MA_WINDOW + core.VOL_WINDOW + 20
    return {BTC: [50000.0 * (1 + i * 0.001) for i in range(n)],
            ETH: [3000.0 * (1 + i * 0.001) for i in range(n)]}


# ------------------------------------------- F1-E: no operar sin todo el precio

@pytest.mark.asyncio
async def test_si_falta_el_precio_de_UN_simbolo_el_ciclo_NO_opera():
    """
    El arreglo de F1-E. Falta ETH: el ciclo no puede saber cuánto vale la
    cartera, así que no toca nada y espera a la hora siguiente.
    """
    executor = MagicMock()
    executor.get_daily_history = AsyncMock(return_value=(_historia_alcista(), True))
    executor.get_prices = AsyncMock(return_value={BTC: 50000.0})   # falta ETH
    executor.execute_order = AsyncMock()

    portfolio = TrendPortfolio(1000.0)
    with patch("src.db.execute", AsyncMock()):
        decision = await trend_cycle(_cfg(), executor, portfolio, None, SIMBOLOS)

    assert decision is None, "el ciclo siguió adelante con un precio faltante"
    executor.execute_order.assert_not_awaited(), "emitió una orden a ciegas"


@pytest.mark.asyncio
async def test_un_precio_en_CERO_cuenta_como_faltante():
    """
    Un cero no es un precio: es una falla que se ve como un número.

    Sin esto, el equity de ese activo daría 0 y el bot creería que la posición
    se evaporó — el mismo desastre que con el precio ausente, pero disfrazado.
    """
    executor = MagicMock()
    executor.get_daily_history = AsyncMock(return_value=(_historia_alcista(), True))
    executor.get_prices = AsyncMock(return_value={BTC: 50000.0, ETH: 0.0})
    executor.execute_order = AsyncMock()

    portfolio = TrendPortfolio(1000.0)
    with patch("src.db.execute", AsyncMock()):
        decision = await trend_cycle(_cfg(), executor, portfolio, None, SIMBOLOS)

    assert decision is None
    executor.execute_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_con_TODOS_los_precios_el_ciclo_opera_normalmente():
    """
    El contrapeso: el candado no puede dejar al bot sin operar nunca.

    Sin este test, un arreglo que devolviera None siempre pasaría los dos de
    arriba y rompería el bot entero sin que nada lo note.
    """
    executor = MagicMock()
    executor.get_daily_history = AsyncMock(return_value=(_historia_alcista(), True))
    executor.get_prices = AsyncMock(return_value={BTC: 50000.0, ETH: 3000.0})
    executor.execute_order = AsyncMock(return_value=None)
    executor.cost_rate = 0.001

    portfolio = TrendPortfolio(1000.0)
    with patch("src.db.execute", AsyncMock()):
        decision = await trend_cycle(_cfg(), executor, portfolio, None, SIMBOLOS)

    assert decision is not None, "con todos los precios el bot tiene que decidir"


# ------------------------------------------ F1-D: validar donde se divide -----

@pytest.mark.asyncio
async def test_execute_order_rechaza_un_precio_en_cero_sin_romperse():
    """
    Antes esto era `ZeroDivisionError` y se caía el ciclo entero.

    El candado va donde se hace la división, no en el llamador: un llamador
    nuevo (una herramienta manual) no heredaría la protección del loop.
    """
    ex = TrendExecutor(_cfg(), notifier=None)
    with patch("src.db.execute", AsyncMock()) as escribir:
        fill = await ex.execute_order(BTC, 500.0, 0.0, "prueba")

    assert fill is None
    escribir.assert_not_awaited(), "registró una orden con precio cero"


@pytest.mark.asyncio
async def test_execute_order_rechaza_un_precio_NEGATIVO():
    """
    El peor de los dos: un precio negativo no explota, devuelve una cantidad
    negativa **en silencio** y la registra como si fuera una orden buena.
    """
    ex = TrendExecutor(_cfg(), notifier=None)
    with patch("src.db.execute", AsyncMock()) as escribir:
        fill = await ex.execute_order(BTC, 500.0, -100.0, "prueba")

    assert fill is None
    escribir.assert_not_awaited()


@pytest.mark.asyncio
async def test_execute_order_con_un_precio_bueno_SI_ejecuta():
    """El contrapeso del candado: que no rechace todo."""
    ex = TrendExecutor(_cfg(), notifier=None)
    with patch("src.db.execute", AsyncMock()):
        fill = await ex.execute_order(BTC, 500.0, 50000.0, "prueba")

    assert fill is not None
    assert fill["qty"] == pytest.approx(0.01)


# ------------------------------------------ F1-A: reconciliar en live ---------

@pytest.mark.asyncio
async def test_en_paper_la_reconciliacion_no_consulta_al_exchange():
    """
    En paper no hay posiciones reales contra las cuales comparar. Fingir que se
    reconcilió sería peor que no hacerlo: daría una tranquilidad falsa.
    """
    ex = TrendExecutor(_cfg(), notifier=None)
    ex._spot = MagicMock()
    ex._spot.fetch_balance = AsyncMock()

    assert await ex.reconciliar_con_el_exchange({BTC: 0.01}) == []
    ex._spot.fetch_balance.assert_not_awaited()


@pytest.mark.asyncio
async def test_en_live_detecta_una_orden_que_el_exchange_tiene_y_la_base_no():
    """
    F1-A. El bot cree tener 0,01 BTC; Binance dice 0,02. La diferencia es
    exactamente una orden que se ejecutó y no llegó a registrarse.
    """
    cfg = {**_cfg(), "paper_trading": {"enabled": False, "initial_balance": 1000.0}}
    ex = TrendExecutor(cfg, notifier=None)
    ex._spot = MagicMock()
    ex._spot.fetch_balance = AsyncMock(return_value={"total": {"BTC": 0.02}})

    assert await ex.reconciliar_con_el_exchange({BTC: 0.01}) == [BTC]


@pytest.mark.asyncio
async def test_en_live_el_polvo_de_redondeo_NO_dispara_una_alerta():
    """
    Los exchanges redondean. Alertar por 0,0000001 de diferencia es la alarma
    del vecino otra vez: salta siempre y deja de mirarse.
    """
    cfg = {**_cfg(), "paper_trading": {"enabled": False, "initial_balance": 1000.0}}
    ex = TrendExecutor(cfg, notifier=None)
    ex._spot = MagicMock()
    ex._spot.fetch_balance = AsyncMock(return_value={"total": {"BTC": 0.010001}})

    assert await ex.reconciliar_con_el_exchange({BTC: 0.01}) == []


@pytest.mark.asyncio
async def test_si_el_exchange_no_contesta_NO_se_reporta_un_descuadre():
    """
    "No pude preguntar" no es lo mismo que "no cuadra".

    Confundirlos haría que cada hipo de red pareciera una orden perdida, y a la
    tercera vez nadie miraría el aviso.
    """
    cfg = {**_cfg(), "paper_trading": {"enabled": False, "initial_balance": 1000.0}}
    ex = TrendExecutor(cfg, notifier=None)
    ex._spot = MagicMock()
    ex._spot.fetch_balance = AsyncMock(side_effect=RuntimeError("timeout"))

    assert await ex.reconciliar_con_el_exchange({BTC: 0.01}) == []


# ------------------------------------------ la base y Telegram ----------------

@pytest.mark.asyncio
async def test_si_Telegram_no_responde_la_orden_igual_queda_registrada():
    """
    El aviso es un lujo; el registro es la contabilidad.

    Si un fallo de Telegram pudiera tumbar la orden, una caída de un servicio
    ajeno se convertiría en un agujero en los libros.
    """
    notifier = MagicMock()
    notifier.send_message = AsyncMock(side_effect=RuntimeError("Telegram caído"))
    ex = TrendExecutor(_cfg(), notifier=notifier)

    with patch("src.db.execute", AsyncMock()) as escribir:
        fill = await ex.execute_order(BTC, 500.0, 50000.0, "prueba")

    assert fill is not None, "un fallo de Telegram tumbó la orden"
    escribir.assert_awaited(), "la orden no quedó registrada"


@pytest.mark.asyncio
async def test_si_la_base_falla_al_registrar_la_orden_el_error_SE_PROPAGA():
    """
    Acá el bot **tiene** que romperse ruidosamente.

    Una orden que se ejecutó y no se pudo registrar es la peor inconsistencia
    posible (F1-A). Tragarse ese error y devolver un fill como si nada dejaría
    al portfolio en memoria contando una orden que la base no tiene — y al
    próximo reinicio, esa orden desaparece.

    Es el único lugar de este archivo donde lo correcto es fallar fuerte.
    """
    ex = TrendExecutor(_cfg(), notifier=None)
    with patch("src.db.execute", AsyncMock(side_effect=RuntimeError("DB caída"))):
        with pytest.raises(RuntimeError, match="DB caída"):
            await ex.execute_order(BTC, 500.0, 50000.0, "prueba")
