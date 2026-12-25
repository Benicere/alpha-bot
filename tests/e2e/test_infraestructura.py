"""
Tests de la infraestructura de test. Sí: tests de los tests.

Antes de confiar en un E2E hay que confiar en la base sobre la que corre. Si el
fixture no aplica bien las migraciones, los tests de la fase 3 podrían pasar
contra un esquema incompleto y no protegerían nada — que es exactamente la forma
que tuvieron los seis bugs del proyecto.

Y sobre todo: acá se verifica **el guard**. Un `dropdb` contra la base real no es
un bug recuperable, así que la protección tiene su propio test.
"""

from __future__ import annotations

import pytest

from tests.e2e.conftest import (
    DB_E2E,
    SUFIJO_EFIMERO,
    _verificar_que_es_efimera,
)


# --------------------------------------------------------------- el guard ---

def test_el_guard_rechaza_una_base_sin_el_sufijo():
    """Cualquier nombre que no sea explícitamente efímero se rechaza."""
    for nombre in ("alpha_bot", "postgres", "alpha_bot_prod", "template1"):
        with pytest.raises(RuntimeError, match="NEGADO"):
            _verificar_que_es_efimera(nombre)


def test_el_guard_rechaza_la_base_REAL_del_proyecto():
    """
    Aunque alguien renombrara la base real con el sufijo efímero, el guard la
    reconoce contra config/infra.yaml y la rechaza igual. Dos condiciones
    independientes: una sola no alcanza.
    """
    from src.config import load_config

    real = load_config()["database"]["name"]
    with pytest.raises(RuntimeError, match="NEGADO"):
        _verificar_que_es_efimera(real)


def test_el_guard_acepta_la_base_efimera():
    _verificar_que_es_efimera(DB_E2E)          # no debe levantar


def test_el_nombre_efimero_es_distinto_del_real():
    """Si algún día coincidieran, el guard nos salva pero igual está mal."""
    from src.config import load_config

    assert DB_E2E != load_config()["database"]["name"]
    assert DB_E2E.endswith(SUFIJO_EFIMERO)


# ------------------------------------------------------- la base de verdad ---

@pytest.mark.e2e
def test_la_base_efimera_se_crea_y_tiene_el_esquema(base_efimera):
    """
    La base existe y tiene las tablas del bot: las migraciones REALES corrieron.

    Si esto falla, todos los E2E de la fase 3 son papel pintado.
    """
    import subprocess

    from tests.e2e.conftest import BIN, _entorno

    r = subprocess.run(
        [str(BIN / "psql"), "-U", "postgres", "-d", base_efimera, "-tAc",
         "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1"],
        env=_entorno(), capture_output=True, text=True,
    )
    tablas = {t.strip() for t in (r.stdout or "").split("\n") if t.strip()}

    for t in ("candles", "trend_trades", "trend_snapshots", "trend_signals"):
        assert t in tablas, f"falta {t}: las migraciones no se aplicaron bien"


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_el_pool_se_conecta_a_la_efimera_y_no_a_la_real(db_e2e, cfg_e2e):
    """El bot, apuntado a la efímera, escribe ahí y no en la base de verdad."""
    fila = await db_e2e.fetch_one("SELECT current_database() AS db")
    assert fila["db"] == cfg_e2e["database"]["name"]
    assert fila["db"].endswith(SUFIJO_EFIMERO)


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_las_tablas_arrancan_vacias_en_cada_test(tablas_limpias):
    """El fixture de limpieza deja la base en cero: los tests no se contaminan."""
    for t in ("trend_trades", "trend_snapshots", "candles"):
        fila = await tablas_limpias.fetch_one(f"SELECT count(*) AS n FROM {t}")
        assert fila["n"] == 0, f"{t} tenía datos de otro test"


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_se_puede_escribir_y_leer_de_verdad(tablas_limpias):
    """
    Ida y vuelta real contra Postgres, sin mocks.

    Es lo que distingue a un E2E: si `db.execute` estuviera roto, un test con la
    base mockeada pasaría igual. Éste no.
    """
    from datetime import UTC, datetime

    await tablas_limpias.execute(
        "INSERT INTO trend_trades (timestamp, symbol, side, usd_amount, quantity,"
        " price, fee_usd, reason, is_paper) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (datetime.now(UTC), "BTC/USDT:USDT", "BUY", 500.0, 0.0064, 78000.0,
         0.35, "test e2e", True),
    )
    fila = await tablas_limpias.fetch_one(
        "SELECT symbol, side, usd_amount FROM trend_trades")
    assert fila["symbol"] == "BTC/USDT:USDT"
    assert fila["side"] == "BUY"
    assert float(fila["usd_amount"]) == 500.0
