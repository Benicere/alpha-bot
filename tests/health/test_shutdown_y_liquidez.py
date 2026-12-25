"""
Tests de `src/shutdown.py` y `src/execution/risk/liquidity.py`.

Dos módulos chicos que estaban sin cobertura y cuya falla es cara:

- **shutdown**: es el freno de mano del operador. Si `is_graceful_stop_requested`
  devolviera `False` por un cambio de rutas, crear el archivo STOP no haría nada
  y el bot seguiría operando creyendo el humano que lo detuvo. Ya pasó una vez
  algo del estilo: el bot no respetaba el archivo STOP y lo delató un import
  muerto (commit 7daa394).

- **liquidity**: es el filtro que impide abrir posiciones en pares donde el
  stake no entra sin mover el precio. Es una de las defensas contra un ARIA.
"""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock

import pytest

from src import shutdown
from src.execution.risk.liquidity import check_liquidity


# ------------------------------------------------------------- shutdown ----

@pytest.fixture
def stop_temporal(tmp_path, monkeypatch):
    """Redirige STOP_FILE a un temporal para no tocar la raíz del repo."""
    ruta = tmp_path / "STOP"
    monkeypatch.setattr(shutdown, "STOP_FILE", str(ruta))
    return ruta


def test_sin_archivo_no_hay_pedido_de_apagado(stop_temporal):
    assert shutdown.is_graceful_stop_requested() is False


def test_con_archivo_hay_pedido_de_apagado(stop_temporal):
    stop_temporal.write_text("")
    assert shutdown.is_graceful_stop_requested() is True


def test_el_archivo_vacio_igual_cuenta(stop_temporal):
    """Se chequea existencia, no contenido: `touch STOP` tiene que alcanzar."""
    stop_temporal.touch()
    assert shutdown.is_graceful_stop_requested() is True


def test_clear_borra_el_archivo(stop_temporal):
    stop_temporal.write_text("")
    shutdown.clear_stop_file()
    assert not stop_temporal.exists()
    assert shutdown.is_graceful_stop_requested() is False


def test_clear_sin_archivo_no_explota(stop_temporal):
    """Se llama en cada arranque, casi siempre sin archivo: no puede fallar."""
    shutdown.clear_stop_file()          # no debe levantar


def test_stop_file_apunta_a_la_raiz_del_repo():
    """
    La ruta real tiene que ser <raíz>/STOP, no relativa al cwd.

    Si fuera relativa, `touch STOP` desde el home del usuario en el VPS crearía
    un archivo que el bot nunca vería — el operador creería haberlo frenado.
    """
    esperado = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(shutdown.__file__))),
        "STOP",
    )
    assert shutdown.STOP_FILE == esperado
    assert os.path.isabs(shutdown.STOP_FILE)


# ------------------------------------------------------------- liquidez ----

def _executor(volumen, minimo=20_000_000):
    """
    Executor mockeado. `volumen` es el quoteVolume de 24h que reporta Binance;
    `None` simula que no se pudo traer el ticker.
    """
    ex = MagicMock()
    ex.cfg = {"data": {"min_daily_volume_usd": minimo}}
    ticker = None if volumen is None else {"quoteVolume": volumen}
    ex.get_ticker_info = AsyncMock(return_value=ticker)
    return ex


@pytest.mark.asyncio
async def test_volumen_alto_pasa_el_filtro():
    ok, motivo = await check_liquidity("BTC/USDT:USDT", _executor(5_000_000_000))
    assert ok is True
    assert motivo == "OK"


@pytest.mark.asyncio
async def test_volumen_bajo_no_pasa():
    """Es la defensa contra operar un par que se secó (el patrón ARIA)."""
    ok, motivo = await check_liquidity("XXX/USDT:USDT", _executor(1_000_000))
    assert ok is False
    assert "1.0M" in motivo and "20M" in motivo, "el rechazo tiene que decir los números"


@pytest.mark.asyncio
async def test_justo_en_el_umbral_pasa():
    """El umbral es inclusivo: exactamente el mínimo alcanza."""
    ok, _ = await check_liquidity("AAA/USDT:USDT", _executor(20_000_000))
    assert ok is True


@pytest.mark.asyncio
async def test_un_pelo_por_debajo_no_pasa():
    ok, _ = await check_liquidity("BBB/USDT:USDT", _executor(19_999_999))
    assert ok is False


@pytest.mark.asyncio
async def test_sin_ticker_no_se_opera():
    """
    Ante un dato ausente, la respuesta segura es NO abrir.

    Un filtro de riesgo que ante la duda deja pasar no es un filtro. El proyecto
    ya se comió un fallback silencioso que devolvía datos viejos sin avisar.
    """
    ok, motivo = await check_liquidity("YYY/USDT:USDT", _executor(None))
    assert ok is False
    assert "Cannot fetch ticker" in motivo


@pytest.mark.asyncio
async def test_ticker_sin_volumen_se_trata_como_cero():
    """Binance a veces devuelve el ticker sin quoteVolume: eso NO puede pasar."""
    ex = MagicMock()
    ex.cfg = {"data": {"min_daily_volume_usd": 20_000_000}}
    ex.get_ticker_info = AsyncMock(return_value={})
    ok, _ = await check_liquidity("CCC/USDT:USDT", ex)
    assert ok is False


@pytest.mark.asyncio
async def test_un_error_del_exchange_se_propaga_y_por_eso_no_abre():
    """
    Documenta el comportamiento REAL: `check_liquidity` no atrapa excepciones.

    Es seguro —si Binance falla, la excepción sube y el trade no se abre— pero
    lo es por consecuencia, no por diseño. Este test fija esa propiedad: si
    alguien agrega un `except` que devuelva `(True, ...)`, falla acá en vez de
    dejar pasar trades a ciegas cuando el exchange se cae.
    """
    ex = MagicMock()
    ex.cfg = {"data": {"min_daily_volume_usd": 20_000_000}}
    ex.get_ticker_info = AsyncMock(side_effect=RuntimeError("binance caido"))

    with pytest.raises(RuntimeError):
        await check_liquidity("ZZZ/USDT:USDT", ex)
