"""
Infraestructura de los tests end-to-end: una base de datos REAL, efímera.

## Por qué existe

La cobertura del proyecto es del 42%, y no está repartida parejo: la lógica pura
está al 94% y los adapters —los que hablan con Postgres y con Binance— al 20%.
No es descuido: esos módulos no se pueden probar con mocks sin dejar de probar lo
único que importa de ellos, que es que **hablen bien con el mundo real**.

El caso testigo es el collector zombie: 42 días con cuatro de sus cinco loops
caídos, el proceso `active`, los trades abriéndose, y nadie enterado. Ningún test
unitario lo habría cazado porque el bug estaba justo en el borde entre el código
y la base de datos. Un E2E que verifique "el collector inserta filas en cada
tabla que dice alimentar" lo habría cazado el primer día.

## Por qué NO usa Docker

Docker Desktop está instalado pero su daemon no corre (verificado el 09/09/2026).
Se usa el PostgreSQL local con una base dedicada, y resulta mejor: arranca en dos
segundos en vez de veinte, no obliga a nadie a levantar Docker antes de correr
los tests, y el patrón ya estaba probado en el repo por
`tools/ops/verificar_backup.py`.

## El guard, que es lo más importante de este archivo

Compartir servidor con la base real significa que un bug en el nombre podría
borrar datos de producción. Por eso `_verificar_que_es_efimera()` corre ANTES de
cualquier `dropdb`, y aborta si el nombre no termina en `_e2e_efimera` o si
coincide con el de `config/infra.yaml`. No es paranoia: este proyecto ya tuvo
cuatro veces el patrón "la herramienta apuntaba a otro lado del que creía".
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import pytest_asyncio

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from src.utils.compat import patch_event_loop  # noqa: E402

patch_event_loop()

# El sufijo es el contrato: cualquier base que se vaya a destruir tiene que
# terminar así. Está acá arriba para que se vea de una.
SUFIJO_EFIMERO = "_e2e_efimera"
DB_E2E = f"alpha_bot{SUFIJO_EFIMERO}"

BIN = Path(r"C:\Program Files\PostgreSQL\18\bin")


def _entorno() -> dict:
    """Variables para psql/alembic apuntando a la base efímera."""
    from dotenv import load_dotenv

    load_dotenv(RAIZ / ".env")
    pw = os.environ.get("POSTGRES_PASSWORD")
    if not pw:
        pytest.skip("falta POSTGRES_PASSWORD en .env: no se puede correr E2E")
    return {**os.environ, "PGPASSWORD": pw, "POSTGRES_DB": DB_E2E}


def _verificar_que_es_efimera(nombre: str) -> None:
    """
    El guard. Corre antes de CUALQUIER operación destructiva.

    Dos condiciones, y las dos tienen que cumplirse:
      1. El nombre termina en el sufijo efímero.
      2. El nombre NO es el de la base configurada del proyecto.

    Si alguna falla, se levanta RuntimeError y el test explota — que es
    exactamente lo que se quiere. Un `dropdb` sobre la base real no es un bug
    recuperable.
    """
    if not nombre.endswith(SUFIJO_EFIMERO):
        raise RuntimeError(
            f"NEGADO: '{nombre}' no termina en '{SUFIJO_EFIMERO}'. "
            "Solo se destruyen bases efímeras."
        )
    from src.config import load_config

    real = load_config()["database"]["name"]
    if nombre == real:
        raise RuntimeError(
            f"NEGADO: '{nombre}' es la base REAL del proyecto (config/infra.yaml). "
            "Jamás se destruye."
        )


def _correr(cmd: list[str], env: dict, permitir_fallo: bool = False):
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, cwd=str(RAIZ))
    if r.returncode != 0 and not permitir_fallo:
        raise RuntimeError(
            f"Falló: {' '.join(str(c) for c in cmd[:3])}...\n{(r.stderr or '')[:500]}"
        )
    return r


def _existe(nombre: str, env: dict) -> bool:
    r = _correr([str(BIN / "psql"), "-U", "postgres", "-d", "postgres", "-tAc",
                 f"SELECT 1 FROM pg_database WHERE datname='{nombre}'"],
                env, permitir_fallo=True)
    return (r.stdout or "").strip() == "1"


def _destruir(nombre: str, env: dict) -> None:
    _verificar_que_es_efimera(nombre)          # el guard, siempre
    # Cerrar conexiones colgadas: si un test dejó el pool abierto, dropdb falla.
    _correr([str(BIN / "psql"), "-U", "postgres", "-d", "postgres", "-tAc",
             f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
             f"WHERE datname='{nombre}' AND pid <> pg_backend_pid()"],
            env, permitir_fallo=True)
    _correr([str(BIN / "dropdb"), "-U", "postgres", "--if-exists", nombre], env)


@pytest.fixture(scope="session")
def base_efimera():
    """
    Crea la base, le aplica las migraciones de Alembic, y la destruye al final.

    Es `scope="session"`: migrar tarda unos segundos y hacerlo por test sería
    tiempo tirado. Cada test se encarga de dejar limpio lo suyo con
    `tablas_limpias`.
    """
    if not BIN.exists():
        pytest.skip(f"no encuentro las herramientas de PostgreSQL en {BIN}")

    env = _entorno()
    _verificar_que_es_efimera(DB_E2E)          # antes de tocar nada

    if _existe(DB_E2E, env):                   # sobra de una corrida interrumpida
        _destruir(DB_E2E, env)

    _correr([str(BIN / "createdb"), "-U", "postgres", DB_E2E], env)
    try:
        # Migraciones REALES: el esquema que se prueba es el que corre en el VPS,
        # no uno escrito a mano para el test. Si una migración se rompe, los E2E
        # fallan — y eso es información, no una molestia.
        _correr([sys.executable, "-m", "alembic", "upgrade", "head"], env)
        yield DB_E2E
    finally:
        _destruir(DB_E2E, env)


@pytest.fixture
def cfg_e2e(base_efimera):
    """Config del proyecto, con la base apuntada a la efímera."""
    from src.config import load_config

    cfg = load_config()
    cfg["database"] = {**cfg["database"], "name": base_efimera}
    cfg["paper_trading"] = {"enabled": True, "initial_balance": 1000.0}
    return cfg


@pytest_asyncio.fixture
async def db_e2e(cfg_e2e):
    """Pool abierto contra la base efímera, cerrado al terminar el test."""
    from src import db

    await db.init_pool(cfg_e2e)
    try:
        yield db
    finally:
        await db.close_pool()


@pytest_asyncio.fixture
async def tablas_limpias(db_e2e):
    """
    Vacía las tablas antes de cada test para que no se contaminen entre sí.

    TRUNCATE y no DELETE: reinicia también las secuencias, así los ids arrancan
    en 1 y un test puede afirmar sobre ellos.
    """
    tablas = ("trend_trades", "trend_snapshots", "trend_signals",
              "candles", "funding_rates", "open_interest")
    for t in tablas:
        await db_e2e.execute(f"TRUNCATE {t} RESTART IDENTITY CASCADE")
    return db_e2e
