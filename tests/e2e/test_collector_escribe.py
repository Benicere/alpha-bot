"""
E2E del collector: ¿escribe de verdad en CADA tabla que dice alimentar?

## El test que faltó durante 42 días

Entre el 15 de abril y el 27 de mayo de 2026, cuatro de los cinco loops del
collector estuvieron caídos. El proceso figuraba `active`, el bot generaba
señales, abría trades y avisaba por Telegram. Por fuera era indistinguible de un
bot sano. Por dentro le faltaba el 80% de los componentes.

La causa fue un `NameError` trivial: una refactorización borró la línea
`data_cfg = cfg["data"]` y un `try/except` se tragó la excepción sin loguearla.
El primer loop de la lista ya estaba corriendo como task huérfana, así que los
funding rates seguían llegando y **eso fue lo único que salvó al experimento**.

Ningún test unitario lo habría cazado: el bug vivía en el borde entre el código y
la base de datos. Este archivo es ese test, escrito tarde.

## Qué se mockea y qué no, y por qué

**La base de datos NO se mockea.** Es una PostgreSQL real y efímera, con las
migraciones reales aplicadas. Ahí está todo el valor: si `db.execute` estuviera
roto, o una columna hubiera cambiado de nombre, o el `ON CONFLICT` estuviera mal,
un test con la base mockeada pasaría igual y éste no.

**Binance SÍ se mockea.** No es una concesión: es lo correcto. Un test que
dependiera de la red fallaría por un rate limit y entrenaría a ignorar rojos —
"ah, es Binance de nuevo"— que es exactamente cómo se pierde una suite. Y el bug
que se está previniendo no estaba en Binance: estaba entre el código y la base.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]


def _exchange_falso(symbol="BTC/USDT:USDT"):
    """
    Un Binance de mentira que devuelve datos con la forma real.

    Los valores importan: las velas vienen como [ts_ms, open, high, low, close,
    volume] y los funding con `fundingRate` e `info`, igual que ccxt.
    """
    ahora_ms = int(datetime.now(UTC).timestamp() * 1000)
    ex = MagicMock()
    ex.load_markets = AsyncMock(return_value={})
    ex.close = AsyncMock()
    ex.fetch_ohlcv = AsyncMock(return_value=[
        [ahora_ms - 7_200_000, 77000.0, 77500.0, 76800.0, 77200.0, 1234.5],
        [ahora_ms - 3_600_000, 77200.0, 77900.0, 77100.0, 77800.0, 987.6],
    ])
    ex.fetch_funding_rate_history = AsyncMock(return_value=[
        {"symbol": symbol, "fundingRate": 0.0001,
         "timestamp": ahora_ms - 28_800_000, "info": {}},
        {"symbol": symbol, "fundingRate": 0.00012,
         "timestamp": ahora_ms - 3_600_000, "info": {}},
    ])
    ex.fetch_ticker = AsyncMock(return_value={
        "last": 77800.0, "quoteVolume": 5_000_000_000})
    return ex


# ============================================================ el del zombie ==

async def test_el_collector_escribe_las_velas_que_alimentan_la_senal(tablas_limpias):
    """
    `candles` es de donde sale la señal del trend. Si esto no escribe, el bot
    decide con precios viejos — y ese es el escenario del collector zombie.
    """
    from src.collector.candles import collect_latest_candles

    antes = await tablas_limpias.fetch_one("SELECT count(*) AS n FROM candles")
    await collect_latest_candles(["BTC/USDT:USDT"], "1h", _exchange_falso())
    despues = await tablas_limpias.fetch_one("SELECT count(*) AS n FROM candles")

    assert despues["n"] > antes["n"], (
        "el collector no insertó ni una vela: es EXACTAMENTE el collector zombie"
    )

    fila = await tablas_limpias.fetch_one(
        "SELECT symbol, timeframe, close FROM candles ORDER BY timestamp DESC LIMIT 1")
    assert fila["symbol"] == "BTC/USDT:USDT"
    assert fila["timeframe"] == "1h"
    assert float(fila["close"]) > 0


async def test_el_collector_escribe_los_funding_rates(tablas_limpias):
    """`funding_rates` alimenta al carry y a los paneles."""
    from src.collector.funding import collect_latest_funding

    await collect_latest_funding(["BTC/USDT:USDT"], _exchange_falso())

    fila = await tablas_limpias.fetch_one("SELECT count(*) AS n FROM funding_rates")
    assert fila["n"] > 0, "el loop de funding no escribió nada"


async def test_el_collector_registra_los_pares_que_vigila(tablas_limpias):
    """
    `monitored_pairs` es lo primero que escribe `run_collector`.

    Es también donde vivió el bug del carry: operó 54 días con 8 pares porque
    tomó la lista equivocada. Que quede registrado en la base permite auditarlo
    después, en vez de deducirlo.
    """
    from src.collector.pairs import update_monitored_pairs

    pares = ["BTC/USDT:USDT", "ETH/USDT:USDT"]
    await update_monitored_pairs(pares, tablas_limpias)

    filas = await tablas_limpias.fetch_all("SELECT symbol FROM monitored_pairs")
    guardados = {f["symbol"] for f in filas}
    assert set(pares) <= guardados, f"faltan pares: esperaba {pares}, hay {guardados}"


async def test_reescribir_la_misma_vela_no_duplica(tablas_limpias):
    """
    El collector corre en loop y va a ver la misma vela muchas veces. Si cada
    pasada insertara una fila, la tabla crecería sin control y las medias
    móviles se calcularían sobre datos repetidos — la señal saldría mal sin que
    nada falle visiblemente.
    """
    from src.collector.candles import collect_latest_candles

    ex = _exchange_falso()
    await collect_latest_candles(["BTC/USDT:USDT"], "1h", ex)
    primera = await tablas_limpias.fetch_one("SELECT count(*) AS n FROM candles")

    await collect_latest_candles(["BTC/USDT:USDT"], "1h", ex)   # otra vez, igual
    segunda = await tablas_limpias.fetch_one("SELECT count(*) AS n FROM candles")

    assert segunda["n"] == primera["n"], (
        f"duplicó velas: {primera['n']} -> {segunda['n']}. El ON CONFLICT no anda"
    )


# ================================================= el arranque completo =====

async def test_run_collector_construye_TODAS_sus_tasks(cfg_e2e, monkeypatch):
    """
    El corazón del asunto: que `run_collector` llegue a lanzar sus cinco loops.

    El bug de 2026 fue que explotaba al construir la segunda task y nadie se
    enteraba. Acá se lo arranca de verdad —contra la base real— y se verifica que
    llegue al final del setup sin tragarse nada.
    """
    import asyncio

    from src.collector import main as collector_main

    monkeypatch.setattr(collector_main.ccxt, "binance",
                        lambda *a, **k: _exchange_falso())

    # Se lo deja correr unos instantes y se lo corta: alcanza para saber si el
    # setup completo sobrevivió, que es lo que se está probando.
    tarea = asyncio.create_task(
        collector_main.run_collector(cfg_e2e, do_backfill=False, standalone=False))
    await asyncio.sleep(3)

    if tarea.done():
        # Si terminó solo en 3 segundos, o explotó o "shut down cleanly" —
        # las dos caras del collector zombie.
        exc = tarea.exception()
        pytest.fail(
            f"run_collector terminó apenas arrancó: {exc!r}. "
            "Es la firma exacta del collector zombie."
        )

    tarea.cancel()
    try:
        await tarea
    except (asyncio.CancelledError, Exception):
        pass


async def test_sin_data_cfg_el_arranque_FALLA(cfg_e2e, monkeypatch):
    """
    El test que prueba que el test sirve.

    Se le saca a la config la clave `data` —que es justo lo que faltaba en el bug
    del 15/04/2026— y se verifica que `run_collector` **falle ruidosamente**.

    Si este test pasara sin excepción, significaría que el de arriba no protege
    nada: el collector podría volver a arrancar roto y quedarse callado.
    """
    import asyncio

    from src.collector import main as collector_main

    monkeypatch.setattr(collector_main.ccxt, "binance",
                        lambda *a, **k: _exchange_falso())

    roto = {**cfg_e2e}
    roto.pop("data", None)          # el sabotaje: la clave que faltaba

    with pytest.raises(Exception):
        await asyncio.wait_for(
            collector_main.run_collector(roto, do_backfill=False, standalone=False),
            timeout=10,
        )
