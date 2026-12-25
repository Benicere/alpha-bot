"""
Tests de las alertas de SLO en `tools/ops/healthcheck.py`.

## Lo que estos tests protegen

Una alerta tiene UN solo modo de fallar feo, y no es el que parece. Que no salte
cuando hay un problema es malo; que salte cuando NO lo hay es peor, porque
entrena al operador a ignorarla, y el día que salte de verdad nadie la mira.
Este proyecto ya lo vivió del otro lado: el umbral de velas estaba en 2h con un
peor caso real de 1,93h — a cuatro minutos de la primera falsa alarma.

Por eso la mayoría de los tests de acá verifican **cuándo NO tiene que alertar**:

- un pico aislado de memoria (lo absorbe el swap),
- un error suelto de Binance dentro de la tolerancia,
- pocas muestras, donde el porcentaje mentiría (1 de 3 es un 33% que no dice nada),
- una base sin la tabla `slo_samples`, que es alertar sobre el instrumento en
  vez de sobre el bot.

Los umbrales viven en `docs/slos.md` con la justificación de cada número. Acá se
verifica el comportamiento, no se re-discuten los valores.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.utils import metricas
from tools.ops import healthcheck as hc


def _fila_memoria(n: int, promedio: float, pico: float) -> dict:
    return {"n": n, "promedio": promedio, "pico": pico}


def _fila_binance(errores: float, total: float, latencia: float | None) -> dict:
    return {"errores": errores, "total": total, "latencia": latencia}


# ------------------------------------------- cuándo NO tiene que alertar ----

@pytest.mark.asyncio
async def test_sin_la_tabla_el_chequeo_se_saltea_y_no_alerta():
    """
    El VPS todavía no tiene la migración aplicada. Eso no es una falla del bot.

    Si esto alertara, el primer efecto del sistema de observabilidad nuevo sería
    mandar dos alertas falsas por hora hasta el deploy.
    """
    roto = AsyncMock(side_effect=Exception('relation "slo_samples" does not exist'))
    with patch("src.db.fetch_one", roto):
        assert (await hc.check_slo_memoria()).ok
        assert (await hc.check_slo_binance()).ok


@pytest.mark.asyncio
async def test_un_pico_aislado_de_memoria_no_alerta():
    """
    Seis horas promediando 441 MB con un pico de 950 no es un problema: el pico
    lo absorben los 2 GB de swap. Lo que mata al proceso es el consumo
    sostenido, y es lo único que se mira.
    """
    with patch("src.db.fetch_one", AsyncMock(return_value=_fila_memoria(6, 441.0, 950.0))):
        check = await hc.check_slo_memoria()
    assert check.ok, "un pico no puede disparar alerta"


@pytest.mark.asyncio
async def test_pocas_muestras_de_memoria_no_alertan():
    """
    Un bot recién arrancado, o Windows —donde `/proc` no existe y
    `memoria_rss_mb()` devuelve None a propósito— no tienen que alertar.
    """
    with patch("src.db.fetch_one", AsyncMock(return_value=_fila_memoria(1, 700.0, 700.0))):
        check = await hc.check_slo_memoria()
    assert check.ok, "con una sola muestra no se concluye nada"


@pytest.mark.asyncio
async def test_un_error_suelto_de_binance_no_alerta():
    """1 de 41 llamadas es 2,4%: por debajo del 5%. Un hipo de red, no una caída."""
    with patch("src.db.fetch_one", AsyncMock(return_value=_fila_binance(1, 41, 0.35))):
        check = await hc.check_slo_binance()
    assert check.ok


@pytest.mark.asyncio
async def test_con_pocas_llamadas_el_porcentaje_no_se_evalua():
    """
    1 error de 3 llamadas es un 33% que no significa nada. Sin el mínimo de
    muestras, la métrica se convierte en un generador de alertas falsas cada vez
    que el bot arranca.
    """
    with patch("src.db.fetch_one", AsyncMock(return_value=_fila_binance(1, 3, 0.4))):
        check = await hc.check_slo_binance()
    assert check.ok
    assert "skip" in check.message


# ------------------------------------------------ cuándo SÍ tiene que alertar

@pytest.mark.asyncio
async def test_memoria_sostenida_arriba_del_limite_alerta():
    """
    700 MB promedio en un VPS de 961: el OOM killer empieza a mirar al bot. Es
    el incidente que se repitió 30 veces en 54 días durante el carry.
    """
    with patch("src.db.fetch_one", AsyncMock(return_value=_fila_memoria(6, 700.0, 740.0))):
        check = await hc.check_slo_memoria()
    assert not check.ok
    assert "700" in check.message


@pytest.mark.asyncio
async def test_binance_fallando_arriba_del_5_por_ciento_alerta():
    with patch("src.db.fetch_one", AsyncMock(return_value=_fila_binance(10, 40, 2.5))):
        check = await hc.check_slo_binance()
    assert not check.ok
    assert "25.0%" in check.message


@pytest.mark.asyncio
async def test_la_alerta_de_binance_incluye_la_latencia():
    """
    Un 0% de errores con 30 segundos de latencia es tan malo como un 50% de
    fallas. Si el número no viaja con la alerta, el operador no lo ve.
    """
    with patch("src.db.fetch_one", AsyncMock(return_value=_fila_binance(10, 40, 12.0))):
        check = await hc.check_slo_binance()
    assert "12.00s" in check.details


# ------------------------------------------------------ el umbral del trend --

def test_el_umbral_de_decision_diaria_deja_margen_pero_no_un_dia_entero():
    """
    26h y no 36h. El peor intervalo real medido sobre 47 decisiones fue de
    24h 16s: 26h deja casi 2h de margen para un reinicio, y 36h dejaría al bot
    perderse un día entero antes de avisar. Un día de demora se come un cuarto
    del resultado anual — el margen no es gratis.
    """
    assert hc.SLO_TREND_DECISION_H > 24, "por debajo de 24h alerta todos los días"
    assert hc.SLO_TREND_DECISION_H < 36, "36h tolera un día perdido"


def test_los_umbrales_de_slo_coinciden_con_los_documentados():
    """
    Los números viven en docs/slos.md con su justificación. Si alguien los
    cambia acá sin actualizar el documento, el umbral queda sin explicación —
    que es exactamente como se llega a una superstición con formato de alerta.
    """
    assert hc.SLO_MEMORIA_MB == 600.0
    assert hc.SLO_BINANCE_ERROR_PCT == 5.0
    assert hc.TABLE_FRESHNESS_THRESHOLDS["candles"].total_seconds() == 3 * 3600


def test_las_metricas_que_consulta_el_healthcheck_existen_en_metricas():
    """
    El healthcheck y el bot tienen que hablar del mismo nombre. Si alguien
    renombra una constante en `metricas.py` y no toca el healthcheck, la query
    devuelve cero filas: el chequeo pasa a decir "sin datos, skip" para siempre
    y nadie se entera de que dejó de vigilar.
    """
    for nombre in (metricas.MEMORIA_RSS_MB, metricas.BINANCE_OK,
                   metricas.BINANCE_ERROR, metricas.BINANCE_LATENCIA):
        assert isinstance(nombre, str) and nombre
