"""
Capa de acceso a Postgres: pool de conexiones async + helpers (execute/fetch).

Diseno:
- Un solo pool global compartido por todo el bot. Se inicia con init_pool() al
  arrancar y se cierra con close_pool() al terminar.
- Los rows vuelven como dicts (psycopg row_factory=dict_row), mas legible que tuplas.
- Funciones de alto nivel (execute, execute_many, fetch_one, fetch_all) que
  abstraen el "abrir conexion / abrir cursor / ejecutar / cerrar".

Por que pool en vez de conexion directa:
El bot abre y cierra muchas queries por minuto (signal loop, exit loop,
collector, snapshots). Sin pool, cada query abre una nueva conexion TCP +
handshake auth — caro y lento. Con pool de 2-10 conexiones, las reusamos.
"""

import logging
from contextlib import asynccontextmanager

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

log = logging.getLogger("alpha_bot.db")

# Variable de modulo (singleton) — el bot solo necesita un pool.
_pool: AsyncConnectionPool | None = None


async def init_pool(cfg: dict) -> AsyncConnectionPool:
    global _pool
    db = cfg["database"]
    conninfo = (
        f"host={db['host']} port={db['port']} dbname={db['name']} "
        f"user={db['user']} password={db['password']}"
    )
    _pool = AsyncConnectionPool(
        conninfo=conninfo,
        min_size=2,
        max_size=10,
        open=False,
        kwargs={"row_factory": dict_row},
    )
    await _pool.open()
    log.info("Database pool opened: %s:%s/%s", db["host"], db["port"], db["name"])
    return _pool


async def close_pool():
    global _pool
    if _pool:
        await _pool.close()
        _pool = None
        log.info("Database pool closed")


@asynccontextmanager
async def get_conn():
    if _pool is None:
        raise RuntimeError("Database pool not initialized. Call init_pool() first.")
    async with _pool.connection() as conn:
        yield conn


async def execute(query: str, params: tuple | list | None = None):
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(query, params)


async def execute_many(query: str, params_seq: list[tuple]):
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.executemany(query, params_seq)


async def fetch_all(query: str, params: tuple | list | None = None) -> list[dict]:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(query, params)
            return await cur.fetchall()


async def fetch_one(query: str, params: tuple | list | None = None) -> dict | None:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(query, params)
            return await cur.fetchone()


async def fetch_required(query: str, params: tuple | list | None = None) -> dict:
    """
    Como `fetch_one`, pero para queries que SIEMPRE devuelven exactamente una fila.

    Dos casos, y son los unicos: agregaciones sin GROUP BY (`SELECT COUNT(*)`
    devuelve una fila con 0 incluso sin datos) e `INSERT ... RETURNING` (si el
    insert funciono, hay fila; si no, ya explotó antes).

    Existe porque el codigo trataba a `fetch_one` como si nunca devolviera None
    e indexaba el resultado de una: `stats["trades_today"]`, `row["id"]`. Si la
    conexion fallaba, eso reventaba con `TypeError: 'NoneType' object is not
    subscriptable` a veinte lineas del problema real. Aca la falla dice que
    pasó y dónde.

    Si esta funcion levanta, no es un caso a manejar con un `try`: es que la DB
    se cayo en el medio de la operacion.
    """
    row = await fetch_one(query, params)
    if row is None:
        raise RuntimeError(
            f"Una query que garantiza una fila devolvio cero: {query.strip()[:120]}. "
            "Sintoma tipico de que la conexion a la DB se corto en el medio."
        )
    return row
