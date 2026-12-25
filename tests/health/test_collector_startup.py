"""
Tests del setup del collector — detectan bugs estilo "collector zombie".

El 27/05/2026 descubrimos que el collector estuvo 42 dias parcialmente caido
por un NameError silencioso en la construccion de tasks. El bug se podia haber
detectado con un test que simplemente ejecute la fase de setup de run_collector
y verifique que no levanta excepciones de simbolos no definidos / atributos
inexistentes.

Estos tests NO conectan a Binance ni tocan la DB real. Solo verifican que el
codigo del collector compila y construye sus tasks sin errores logicos.
"""

import asyncio
import inspect
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _sin_red(collector_main, exchange):
    """
    Los parches que dejan correr run_collector sin red ni base: Binance falso, base
    falsa y los cuatro loops reemplazados por uno que vuelve enseguida. Los usan los
    tests que arrancan el collector entero.
    """
    from contextlib import ExitStack

    fake_db = MagicMock()
    fake_db._pool = "fake"  # truthy: salta init_pool
    fake_db.close_pool = AsyncMock()

    async def noop_loop(*args, **kwargs):
        await asyncio.sleep(0.01)

    pila = ExitStack()
    mock_ccxt = pila.enter_context(patch.object(collector_main, "ccxt"))
    mock_ccxt.binance.return_value = exchange
    pila.enter_context(patch.object(collector_main, "db", fake_db))
    pila.enter_context(patch.object(collector_main, "get_whitelist_pairs",
                                    return_value=["BTC/USDT:USDT"]))
    pila.enter_context(patch.object(collector_main, "update_monitored_pairs", new=AsyncMock()))
    for loop in ("_funding_loop", "_oi_loop", "_candle_loop", "_pair_refresh_loop"):
        pila.enter_context(patch.object(collector_main, loop, new=noop_loop))
    return pila


def _exchange_falso():
    ex = MagicMock()
    ex.load_markets = AsyncMock(return_value={})
    ex.close = AsyncMock()
    return ex


# -- Tests de chequeo estatico ------------------------------------------------

def test_collector_module_compiles_without_undefined_names():
    """
    Carga el modulo del collector y verifica que no haya nombres no definidos
    a nivel modulo. Esto NO detecta NameError dentro de funciones (esos solo
    aparecen al ejecutar), pero captura imports rotos.
    """
    import src.collector.main as collector_main
    assert collector_main.run_collector is not None
    assert collector_main._funding_loop is not None
    assert collector_main._oi_loop is not None
    assert collector_main._candle_loop is not None
    assert collector_main._pair_refresh_loop is not None


def test_run_collector_has_data_cfg_definition():
    """
    Inspecciona el codigo de run_collector buscando la linea
    `data_cfg = cfg["data"]`. Este es el bug exacto que rompio el bot 42 dias
    el 15/04/2026. Si alguien borra esa linea en una refactorizacion futura,
    este test falla en CI antes del deploy.
    """
    import src.collector.main as collector_main
    src_code = inspect.getsource(collector_main.run_collector)
    assert "data_cfg = cfg[" in src_code, (
        "run_collector debe asignar `data_cfg = cfg['data']` antes de "
        "construir las tasks. Sin esto, _oi_loop/_candle_loop/_pair_refresh_loop "
        "fallan con NameError y solo _funding_loop sobrevive como task huerfana. "
        "Ver caso de estudio 'Collector Zombie' en CLAUDE.md."
    )


def test_run_collector_logs_exceptions_in_except():
    """
    Verifica que el except del setup loggee con exc_info. El 15/04/2026 el
    bug del NameError no aparecia en logs porque el except era 'except: pass'.
    Cualquier refactorizacion que vuelva a silenciar el error debe fallar en CI.
    """
    import src.collector.main as collector_main
    src_code = inspect.getsource(collector_main.run_collector)
    # Buscamos que haya un log.error con exc_info dentro del except del setup
    assert "exc_info=True" in src_code, (
        "El except de run_collector debe loggear con exc_info=True. "
        "Si no, errores como NameError quedan silenciados y el bot vive en "
        "estado zombie sin que nadie lo note."
    )


# -- Test funcional: simular setup completo ----------------------------------

@pytest.mark.asyncio
async def test_run_collector_setup_does_not_raise():  # noqa: D401
    """
    Ejecuta run_collector con todo mockeado (DB, ccxt, signals) hasta que
    arranca las tasks, despues lo cancela. Si hay NameError o cualquier
    excepcion durante el setup/construccion de tasks, el test falla.

    Este test habria detectado el bug del collector zombie del 15/04/2026.
    """
    import src.collector.main as collector_main

    # Config minimo que cubre todo lo que run_collector espera
    cfg = {
        "data": {
            "funding_backfill_days": 90,
            "oi_interval_seconds": 300,
            "candle_timeframe": "1h",
            "min_daily_volume_usd": 20_000_000,
        },
        "database": {"host": "localhost", "port": 5432, "name": "test", "user": "test"},
    }

    with _sin_red(collector_main, _exchange_falso()):
        # Si hay NameError durante setup (ej. data_cfg no definido), explota aca.
        # Si todo el setup sale OK, run_collector termina porque los loops
        # mockeados son no-ops y devuelven rapido.
        try:
            await asyncio.wait_for(
                collector_main.run_collector(cfg, do_backfill=False, standalone=False),
                timeout=5.0,
            )
        except TimeoutError:
            # Tambien valido — significa que el setup fue OK y entro al loop principal.
            pass


# -- Catálogo de mercados compartido (18/11/2026) -----------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("prestado", [False, True])
async def test_collector_baja_el_catalogo_solo_si_no_se_lo_prestan(prestado):
    """
    El catálogo de Binance ocupa ~112 MB por copia. Con `catalogo_de`, el
    collector usa el de otra conexión (la del trader) y NO baja uno propio;
    sin él, se comporta como siempre (lo usan trend_main, carry_main y main).
    """
    import src.collector.main as collector_main

    cfg = {"data": {"funding_backfill_days": 90, "oi_interval_seconds": 300,
                    "candle_timeframe": "1h"}}
    propio = _exchange_falso()
    ajeno = _exchange_falso()

    with _sin_red(collector_main, propio):
        await asyncio.wait_for(collector_main.run_collector(
            cfg, standalone=False, catalogo_de=ajeno if prestado else None), timeout=5.0)

    if prestado:
        ajeno.load_markets.assert_awaited_once()
        propio.set_markets_from_exchange.assert_called_once_with(ajeno)
        propio.load_markets.assert_not_awaited()
    else:
        propio.load_markets.assert_awaited_once()
        propio.set_markets_from_exchange.assert_not_called()
    propio.close.assert_awaited_once()


def test_llm_main_le_presta_el_catalogo_al_collector():
    """Si alguien saca el préstamo, el bot vuelve a ocupar ~112 MB de más sin avisar."""
    import src.llm_main as llm_main
    assert "catalogo_de=mercado.binance" in inspect.getsource(llm_main.run)


@pytest.mark.asyncio
async def test_si_falla_el_catalogo_queda_en_el_log_y_se_cierra_la_conexion(caplog):
    """
    El collector corre como tarea que nadie espera. Si la carga del catálogo fallaba
    antes del try, moría sin dejar rastro y sin cerrar su conexión (revisión 01/12/2026).
    """
    import src.collector.main as collector_main

    cfg = {"data": {"funding_backfill_days": 90, "oi_interval_seconds": 300,
                    "candle_timeframe": "1h"}}
    propio = _exchange_falso()
    propio.load_markets = AsyncMock(side_effect=TimeoutError("Binance no contesta"))

    with _sin_red(collector_main, propio), caplog.at_level("ERROR"):
        with pytest.raises(TimeoutError):
            await collector_main.run_collector(cfg, standalone=False)

    assert "Collector setup/run crashed" in caplog.text
    propio.close.assert_awaited_once()
