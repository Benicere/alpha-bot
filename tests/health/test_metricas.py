"""
Tests de `src/utils/metricas.py` — la instrumentación de los SLOs.

## Lo único que estos tests tienen que garantizar

**Que medir nunca rompa lo medido.** Es la regla del módulo y es innegociable: si
la base está caída, si la tabla no existe, si alguien renombró una columna, el
bot tiene que seguir decidiendo igual. Una métrica perdida es un dato que falta;
un bot caído por intentar guardar una métrica es un problema de verdad.

Este proyecto agregó instrumentación **después** de que el OOM killer matara el
proceso 30 veces en 54 días. Sería una ironía cara que el mecanismo puesto para
detectar caídas se convirtiera en una causa de caídas.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.utils import metricas


# ------------------------------------- lo que nunca puede pasar -------------

@pytest.mark.asyncio
async def test_si_la_base_esta_caida_registrar_NO_levanta():
    """
    El caso que importa: la base no responde y el bot sigue andando.

    Si este test fallara, un problema de base pasaría de "no tengo métricas" a
    "el bot no opera" — convertir una molestia en un incidente.
    """
    with patch("src.db.execute", AsyncMock(side_effect=RuntimeError("DB caída"))):
        await metricas.registrar(metricas.CICLO_DURACION, 1.5)   # no debe levantar


@pytest.mark.asyncio
async def test_si_la_tabla_no_existe_tampoco_levanta():
    """Un VPS sin la migración aplicada todavía no puede quedarse sin bot."""
    import psycopg

    fallo = AsyncMock(side_effect=psycopg.errors.UndefinedTable("no existe"))
    with patch("src.db.execute", fallo):
        await metricas.registrar(metricas.MEMORIA_RSS_MB, 400.0)


@pytest.mark.asyncio
async def test_medir_deja_pasar_la_excepcion_del_bloque():
    """
    `medir` observa, no interfiere.

    Si el bloque medido falla, la excepción tiene que llegar a quien la maneja —
    el loop del trend la loguea con traza y reintenta a la hora. Tragarla acá
    sería el patrón que costó 42 días con el collector zombie.
    """
    with patch("src.db.execute", AsyncMock()):
        with pytest.raises(ValueError, match="el bloque falló"):
            async with metricas.medir(metricas.CICLO_DURACION):
                raise ValueError("el bloque falló")


@pytest.mark.asyncio
async def test_medir_registra_igual_cuando_el_bloque_falla():
    """
    El tiempo hasta el error también es información: un ciclo que revienta a los
    30 segundos dice algo distinto de uno que revienta al instante.
    """
    ejecutado = AsyncMock()
    with patch("src.db.execute", ejecutado):
        with pytest.raises(ValueError):
            async with metricas.medir(metricas.CICLO_DURACION):
                raise ValueError("boom")

    ejecutado.assert_awaited(), "no registró la duración del bloque que falló"


@pytest.mark.asyncio
async def test_si_registrar_falla_medir_tampoco_rompe():
    """Cinturón y tiradores: falla el bloque Y falla el registro."""
    with patch("src.db.execute", AsyncMock(side_effect=RuntimeError("DB caída"))):
        with pytest.raises(ValueError):
            async with metricas.medir(metricas.CICLO_DURACION):
                raise ValueError("boom")


# --------------------------------------------- lo que sí tiene que hacer ----

@pytest.mark.asyncio
async def test_registrar_guarda_la_metrica_con_su_valor():
    ejecutado = AsyncMock()
    with patch("src.db.execute", ejecutado):
        await metricas.registrar(metricas.CICLO_DURACION, 2.5, "trend")

    args = ejecutado.await_args.args
    assert "slo_samples" in args[0]
    assert args[1][0] == metricas.CICLO_DURACION
    assert args[1][1] == 2.5
    assert args[1][2] == "trend"


@pytest.mark.asyncio
async def test_medir_registra_una_duracion_positiva():
    ejecutado = AsyncMock()
    with patch("src.db.execute", ejecutado):
        async with metricas.medir(metricas.CICLO_DURACION):
            pass

    duracion = ejecutado.await_args.args[1][1]
    assert duracion >= 0, "una duración no puede ser negativa"


@pytest.mark.asyncio
async def test_una_llamada_externa_registra_resultado_Y_latencia():
    """
    Las dos juntas, siempre. Un 0% de errores con 30 segundos de latencia es tan
    malo como un 50% de fallas, y con una sola de las dos métricas no se ve.
    """
    ejecutado = AsyncMock()
    with patch("src.db.execute", ejecutado):
        await metricas.registrar_llamada_externa("fetch_ticker", True, 0.35)

    registradas = [c.args[1][0] for c in ejecutado.await_args_list]
    assert metricas.BINANCE_OK in registradas
    assert metricas.BINANCE_LATENCIA in registradas


@pytest.mark.asyncio
async def test_una_llamada_fallida_se_registra_como_error():
    ejecutado = AsyncMock()
    with patch("src.db.execute", ejecutado):
        await metricas.registrar_llamada_externa("fetch_ticker", False, 5.0)

    registradas = [c.args[1][0] for c in ejecutado.await_args_list]
    assert metricas.BINANCE_ERROR in registradas
    assert metricas.BINANCE_OK not in registradas


def test_la_memoria_se_lee_o_devuelve_None_sin_explotar():
    """
    En Linux (el VPS) lee /proc; en Windows devuelve None y el SLO no aplica.

    Lo que NO puede hacer es levantar: se llama una vez por hora desde el loop
    del bot.
    """
    rss = metricas.memoria_rss_mb()
    assert rss is None or rss > 0


def test_los_nombres_de_las_metricas_no_se_repiten():
    """
    Cada métrica tiene un nombre y uno solo.

    Sin esto se termina con "ciclo_duracion" y "ciclo_duracion_s" midiendo lo
    mismo en dos filas distintas, y los paneles muestran la mitad de los datos.
    """
    nombres = [metricas.CICLO_DURACION, metricas.BINANCE_LATENCIA,
               metricas.BINANCE_ERROR, metricas.BINANCE_OK,
               metricas.MEMORIA_RSS_MB]
    assert len(nombres) == len(set(nombres))
