"""
El extintor probado: que el proyecto se pueda levantar DESDE CERO.

## Por qué esto merece un archivo propio

El 09/09/2026 el primer E2E descubrió que `alembic upgrade head` fallaba sobre
una base vacía: `strength_pct` la creaba el `schema.sql` y la volvía a crear la
migración `d3e4f5a6b7c8`. **El proyecto no se podía reconstruir desde cero y
nadie lo sabía**, porque tanto la base del VPS como la local se habían armado
marcando las migraciones como aplicadas sin ejecutarlas (`alembic stamp`).

Ese fue el síntoma. La enfermedad es que **nada garantizaba** que el sistema se
pudiera levantar en una máquina limpia. Se arregló aquella migración puntual,
pero la próxima puede volver a romperlo igual.

*Es el extintor colgado en la pared: se ve impecable, y hasta que alguien no lo
descarga no hay forma de saber si adentro hay algo.*

Estos tests lo descargan. Cubren el camino entero: base vacía → migraciones →
config → arranque → **el bot toma una decisión**. Si algún día ese camino se
rompe, se rompe acá y no el día del incendio.

## Lo que NO prueban

Que el bot decida *bien*. Eso lo verifica `trend_replay.py` contra seis años de
backtest. Acá solo interesa que el camino de cero a la primera decisión exista y
esté completo.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from tests.e2e.conftest import (
    BIN,
    RAIZ,
    SUFIJO_EFIMERO,
    _correr,
    _destruir,
    _entorno,
    _existe,
)

# Base propia, distinta de la de sesión: estos tests crean y destruyen su
# esquema entero, y hacerlo sobre la base compartida rompería a los demás.
DB_CERO = f"alpha_bot_cero{SUFIJO_EFIMERO}"


@pytest.fixture
def base_vacia():
    """Una base recién creada, SIN esquema. El punto de partida de un clon nuevo."""
    if not BIN.exists():
        pytest.skip(f"no encuentro las herramientas de PostgreSQL en {BIN}")

    env = {**_entorno(), "POSTGRES_DB": DB_CERO}
    if _existe(DB_CERO, env):
        _destruir(DB_CERO, env)
    _correr([str(BIN / "createdb"), "-U", "postgres", DB_CERO], env)
    try:
        yield env
    finally:
        _destruir(DB_CERO, env)


def _tablas(env: dict) -> set[str]:
    r = _correr([str(BIN / "psql"), "-U", "postgres", "-d", DB_CERO, "-tAc",
                 "SELECT table_name FROM information_schema.tables "
                 "WHERE table_schema='public'"], env)
    return {t.strip() for t in (r.stdout or "").splitlines() if t.strip()}


# ------------------------------------------------------ de cero al esquema ---

@pytest.mark.e2e
def test_alembic_upgrade_levanta_el_esquema_desde_una_base_VACIA(base_vacia):
    """
    El test que faltaba el 09/09/2026.

    Sobre una base sin una sola tabla, `alembic upgrade head` tiene que dejar el
    esquema completo. Si falla, el proyecto no se puede reconstruir — y eso se
    descubre el día que hay que reconstruirlo, o sea el peor día posible.
    """
    env = base_vacia
    assert _tablas(env) == set(), "la base tenía que arrancar vacía"

    _correr([sys.executable, "-m", "alembic", "upgrade", "head"], env)

    tablas = _tablas(env)
    # Las que el bot que corre HOY necesita para operar y rendir cuentas.
    for imprescindible in ("trend_trades", "trend_signals", "trend_snapshots",
                           "candles", "slo_samples", "alembic_version"):
        assert imprescindible in tablas, (
            f"falta '{imprescindible}' tras migrar de cero (hay {len(tablas)} tablas)")


@pytest.mark.e2e
def test_migrar_dos_veces_no_rompe(base_vacia):
    """
    Idempotencia: correr `upgrade head` sobre una base ya migrada no hace nada.

    Es el caso real de un deploy que se corre dos veces —pasa— y el que atrapó
    el bug de `strength_pct`.
    """
    env = base_vacia
    _correr([sys.executable, "-m", "alembic", "upgrade", "head"], env)
    primera = _tablas(env)

    _correr([sys.executable, "-m", "alembic", "upgrade", "head"], env)

    assert _tablas(env) == primera, "la segunda migración cambió el esquema"


# --------------------------------------------------------- ida y vuelta ------

# El baseline (b8914ae4558c) aplica sql/schema.sql entero y su downgrade levanta
# NotImplementedError A PROPÓSITO: para borrar todo está DROP DATABASE. Así que
# la vuelta atrás se prueba sobre las migraciones POSTERIORES, que son las que
# se aplican en un deploy y las únicas que alguien querría revertir.
BASELINE = "b8914ae4558c"


@pytest.mark.e2e
def test_las_migraciones_bajan_y_vuelven_a_subir(base_vacia):
    """
    De `head` hasta el baseline y de vuelta a `head`.

    Un `downgrade` roto significa que **no hay vuelta atrás**: si una migración
    sale mal en producción, la única salida es restaurar un backup. Es la
    diferencia entre un mal rato y una noche entera.

    Y probar solo la bajada no alcanza: lo que importa es que después se pueda
    volver a subir. Una bajada que deja restos convierte la base en algo que no
    es ni lo viejo ni lo nuevo — el peor lugar donde quedar a las 3 de la mañana.
    """
    env = base_vacia
    _correr([sys.executable, "-m", "alembic", "upgrade", "head"], env)
    completo = _tablas(env)
    assert "slo_samples" in completo, "chequeo inválido: no llegó a migrar"

    _correr([sys.executable, "-m", "alembic", "downgrade", BASELINE], env)
    tras_bajar = _tablas(env)
    assert "slo_samples" not in tras_bajar, (
        "el downgrade no borró slo_samples: dejó restos de una versión posterior")
    assert "trend_trades" not in tras_bajar, "el downgrade no limpió las tablas del trend"

    _correr([sys.executable, "-m", "alembic", "upgrade", "head"], env)
    assert _tablas(env) == completo, (
        "tras bajar y volver a subir, el esquema NO quedó igual — la ida y la "
        "vuelta no son simétricas")


@pytest.mark.e2e
def test_el_baseline_se_niega_a_bajar_y_eso_esta_BIEN(base_vacia):
    """
    Fija una decisión deliberada para que no se pierda por descuido.

    El baseline aplica `sql/schema.sql` completo; un downgrade tendría que
    adivinar cómo deshacerlo y lo más probable es que lo haga mal. Se eligió que
    falle ruidosamente en vez de dejar la base a medio desarmar.

    Si algún día alguien "arregla" ese NotImplementedError, este test le va a
    avisar que estaba puesto a propósito.
    """
    env = base_vacia
    _correr([sys.executable, "-m", "alembic", "upgrade", "head"], env)

    r = _correr([sys.executable, "-m", "alembic", "downgrade", "base"], env,
                permitir_fallo=True)
    assert r.returncode != 0, "el baseline bajó en silencio: se perdió el candado"
    assert "NotImplementedError" in (r.stderr or ""), (
        "falló, pero no por el motivo esperado: revisar qué se rompió")


# ------------------------------------------- de cero a la primera decisión ---

@pytest.mark.e2e
@pytest.mark.asyncio
async def test_de_una_base_vacia_hasta_que_el_bot_DECIDE(base_vacia):
    """
    El camino completo, que es el que importa: base vacía, migraciones, config,
    datos, arranque, y el bot toma su decisión y la deja registrada.

    Cada paso por separado ya está cubierto en otro lado. Lo que se prueba acá es
    que **encadenen**: la mayoría de las fallas de reproducibilidad no están en
    una pieza sino en la junta entre dos.
    """
    from datetime import UTC, datetime, timedelta
    from unittest.mock import AsyncMock, patch

    env = base_vacia
    _correr([sys.executable, "-m", "alembic", "upgrade", "head"], env)

    from src import db
    from src.config import load_config
    from src.trend import core
    from src.trend.live import TrendExecutor
    from src.trend.loop import trend_cycle
    from src.trend.portfolio import TrendPortfolio

    cfg = load_config()
    cfg["database"] = {**cfg["database"], "name": DB_CERO}
    cfg["paper_trading"] = {"enabled": True, "initial_balance": 1000.0}

    await db.init_pool(cfg)
    try:
        # Velas: las mínimas para que la MA de 200 días exista. Sin esto el bot
        # se niega a operar, que es lo correcto pero no lo que se prueba acá.
        dias = core.MA_WINDOW + core.VOL_WINDOW + 20
        base_ts = datetime.now(UTC) - timedelta(days=dias)
        for s, precio in (("BTC/USDT:USDT", 50000.0), ("ETH/USDT:USDT", 3000.0)):
            for d in range(dias):
                # Serie creciente: la señal queda encendida y el bot COMPRA,
                # que ejercita el camino entero hasta la orden.
                px = precio * (1 + d * 0.001)
                await db.execute(
                    "INSERT INTO candles (symbol, timeframe, timestamp, open, high,"
                    " low, close, volume) VALUES (%s,'1h',%s,%s,%s,%s,%s,%s)",
                    (s, base_ts + timedelta(days=d), px, px, px, px, 100.0))

        portfolio = TrendPortfolio(1000.0, is_paper=True)
        await portfolio.init()
        assert portfolio.cash == 1000.0, "una base nueva arranca con el capital intacto"

        executor = TrendExecutor(cfg, notifier=None)
        # Binance mockeado a propósito: un test de reproducibilidad que dependa
        # de la red falla algún día por un rate limit y entrena a ignorar rojos.
        with patch.object(TrendExecutor, "get_prices", AsyncMock(return_value={
                "BTC/USDT:USDT": 50000.0, "ETH/USDT:USDT": 3000.0})):
            decision = await trend_cycle(
                cfg, executor, portfolio, None,
                ["BTC/USDT:USDT", "ETH/USDT:USDT"])

        assert decision is not None, (
            "el bot NO llegó a decidir sobre una base recién creada")

        registro = await db.fetch_one(
            "SELECT COUNT(*) AS n FROM trend_signals WHERE is_paper = true")
        assert registro["n"] == 1, "la decisión no quedó registrada"

        # Y que la contabilidad cierre: el equity tiene que seguir siendo el
        # capital inicial menos las comisiones, no un número inventado.
        ordenes = await db.fetch_one(
            "SELECT COUNT(*) AS n, COALESCE(SUM(fee_usd), 0) AS fees "
            "FROM trend_trades WHERE is_paper = true")
        equity = portfolio.equity({"BTC/USDT:USDT": 50000.0, "ETH/USDT:USDT": 3000.0})
        assert abs(equity - (1000.0 - float(ordenes["fees"]))) < 0.01, (
            f"la contabilidad no cierra: equity ${equity:.2f} contra "
            f"$1000 menos ${float(ordenes['fees']):.2f} de comisiones")
    finally:
        await db.close_pool()


@pytest.mark.e2e
def test_el_esquema_de_cero_coincide_con_el_de_la_base_de_sesion(base_vacia,
                                                                 base_efimera):
    """
    Las dos bases se arman con el mismo `alembic upgrade head`, así que tienen
    que quedar idénticas.

    Si difirieran, alguna de las dos no sería el esquema real y todos los E2E
    estarían probando contra algo que no existe en producción.
    """
    env = base_vacia
    _correr([sys.executable, "-m", "alembic", "upgrade", "head"], env)

    de_sesion = subprocess.run(
        [str(BIN / "psql"), "-U", "postgres", "-d", base_efimera, "-tAc",
         "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"],
        env=_entorno(), capture_output=True, text=True, cwd=str(RAIZ))
    esperadas = {t.strip() for t in (de_sesion.stdout or "").splitlines() if t.strip()}

    assert esperadas, "no pude leer el esquema de la base de sesión: chequeo inválido"
    assert _tablas(env) == esperadas
