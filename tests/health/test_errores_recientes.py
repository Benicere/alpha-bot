"""
Tests del contador de errores del log (`check_recent_errors`).

## El bug que originó estos tests

El 10/09/2026, con el bot recién arrancado, el healthcheck del VPS informaba
"5 errores recientes". **Los cinco eran de agosto**: timeouts transitorios del
WebSocket de liquidaciones, ya reintentados y resueltos hacía semanas.

La causa: el chequeo contaba errores en las últimas 1000 líneas del log, y este
bot escribe tan poco que 1000 líneas cubren un mes entero. La palabra
"recientes" del mensaje era falsa.

No alertaba de más **por casualidad** —eran 5 y el umbral es 10—, pero el día
que alertara lo iba a hacer por errores viejos ya arreglados. Que es la peor
razón posible para despertar a alguien: mandás a revisar algo que no está
pasando, y la próxima vez ya nadie mira.

## Qué fijan estos tests

Que la ventana sea de TIEMPO, y que el chequeo **nunca apruebe sin haber
mirado**: si no puede parsear el log, tiene que decirlo en vez de contar cero.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from tools.ops import healthcheck as hc


def _log(lineas: list[str]) -> MagicMock:
    """Simula el `tail` del archivo de log."""
    return MagicMock(stdout="\n".join(lineas))


def _linea(cuando: datetime, nivel: str = "ERROR", texto: str = "algo falló") -> str:
    # El formato real de src/utils/logging.py
    return f"{cuando:%Y-%m-%d %H:%M:%S} | {nivel:<8} | alpha_bot.collector | {texto}"


# ----------------------------------------------------- el bug que lo origino --

@pytest.mark.asyncio
async def test_errores_de_hace_un_mes_NO_son_recientes():
    """
    El caso exacto del 10/09/2026: cinco errores viejos en el log.

    Con el contador viejo (por líneas) estos cinco se informaban como
    "recientes". Ahora tienen que contar cero.
    """
    hace_un_mes = datetime.now() - timedelta(days=29)
    lineas = [_linea(hace_un_mes + timedelta(hours=i), texto="WS timeout")
              for i in range(5)]
    lineas.append(_linea(datetime.now(), nivel="INFO", texto="todo normal"))

    with patch("pathlib.Path.exists", return_value=True), \
         patch("subprocess.run", return_value=_log(lineas)):
        check = await hc.check_recent_errors()

    assert check.ok
    assert "0 errores" in check.message, f"contó errores de hace un mes: {check.message}"


@pytest.mark.asyncio
async def test_una_racha_de_ahora_SI_alerta():
    """Doce errores en la última hora es lo que el chequeo existe para ver."""
    ahora = datetime.now()
    lineas = [_linea(ahora - timedelta(minutes=i)) for i in range(12)]

    with patch("pathlib.Path.exists", return_value=True), \
         patch("subprocess.run", return_value=_log(lineas)):
        check = await hc.check_recent_errors()

    assert not check.ok
    assert "12 errores" in check.message


@pytest.mark.asyncio
async def test_unos_pocos_errores_de_ahora_no_alertan():
    """
    Tres timeouts de red en seis horas es ruido normal, no una racha.

    El umbral tiene que dejar pasar lo transitorio: el histórico real de este
    bot son ~5 errores por MES, todos reintentados con éxito.
    """
    ahora = datetime.now()
    lineas = [_linea(ahora - timedelta(minutes=m)) for m in (5, 60, 200)]

    with patch("pathlib.Path.exists", return_value=True), \
         patch("subprocess.run", return_value=_log(lineas)):
        check = await hc.check_recent_errors()

    assert check.ok


@pytest.mark.asyncio
async def test_el_borde_de_la_ventana_deja_afuera_lo_viejo():
    """Justo adentro cuenta, justo afuera no. La ventana tiene que ser real."""
    ahora = datetime.now()
    adentro = _linea(ahora - timedelta(hours=hc.ERRORES_VENTANA_H - 1))
    afuera = _linea(ahora - timedelta(hours=hc.ERRORES_VENTANA_H + 1))

    with patch("pathlib.Path.exists", return_value=True), \
         patch("subprocess.run", return_value=_log([afuera, adentro])):
        check = await hc.check_recent_errors()

    assert "1 errores" in check.message, f"la ventana no filtra bien: {check.message}"


# -------------------------------------- no aprobar sin haber mirado ----------

@pytest.mark.asyncio
async def test_si_no_puede_parsear_el_log_lo_DICE_en_vez_de_contar_cero():
    """
    Con el log en formato JSON ninguna línea parsea.

    Lo importante es que NO devuelva "0 errores, todo bien": eso sería aprobar
    sin haber mirado, y el chequeo dejaría de vigilar sin que nadie se entere.
    Es el mismo modo de falla que un validador que dice "todo OK" con el filtro
    roto — más peligroso que uno que falla ruidosamente.
    """
    lineas = ['{"ts": "2026-09-10T07:32:52Z", "level": "ERROR", "message": "x"}'] * 5

    with patch("pathlib.Path.exists", return_value=True), \
         patch("subprocess.run", return_value=_log(lineas)):
        check = await hc.check_recent_errors()

    assert check.ok, "no es una falla del bot, no debe alertar"
    assert "0 errores" not in check.message, "dijo 'cero errores' sin poder mirar"
    assert "skip" in check.message


@pytest.mark.asyncio
async def test_las_lineas_de_traceback_no_rompen_el_conteo():
    """
    Un traceback son varias líneas sin fecha debajo de la que sí la tiene.

    No deben contarse ni hacer fallar el parseo: el error es uno solo.
    """
    ahora = datetime.now()
    lineas = [
        _linea(ahora, texto="Trend cycle error: boom"),
        "Traceback (most recent call last):",
        '  File "/home/deploy/alpha_bot/src/trend/loop.py", line 51, in run',
        "ValueError: boom",
    ]

    with patch("pathlib.Path.exists", return_value=True), \
         patch("subprocess.run", return_value=_log(lineas)):
        check = await hc.check_recent_errors()

    assert check.ok
    assert "1 errores" in check.message


@pytest.mark.asyncio
async def test_sin_archivo_de_log_se_saltea():
    """En la PC de desarrollo la ruta del VPS no existe. No es una falla."""
    with patch("pathlib.Path.exists", return_value=False):
        check = await hc.check_recent_errors()
    assert check.ok
    assert "skip" in check.message


def test_la_ventana_es_de_horas_y_el_umbral_tolera_lo_transitorio():
    """
    Los dos números, fijados con su razón.

    6h para que una racha se vea el mismo día. 10 errores porque el histórico
    real son ~5 por mes: por debajo de eso, alertaría por ruido de red.
    """
    assert hc.ERRORES_VENTANA_H == 6
    assert hc.ERRORES_MAXIMO == 10
