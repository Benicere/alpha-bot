"""
Utilidades compartidas entre los scripts de tools/ops/.

Tanto healthcheck.py como status.py necesitan: formatear edades de timestamps,
leer freshness de tablas de la DB, formatear con colores ANSI. En vez de
duplicar el codigo se centraliza aca.

El prefijo `_` del modulo indica "interno al paquete tools.ops" — no esta
pensado para ser importado desde src/.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, UTC

from src import db


# -- Formateo --------------------------------------------------------------

def format_age(td: timedelta) -> str:
    """
    Formato legible de un timedelta: '45m', '3h 20m', '2d 4h'.

    Si td es negativo (caso de timestamps en el futuro, como los funding rates
    de Binance que se publican con timestamp del proximo cierre), se prefija
    con 'in ' para no confundir al lector.
    """
    s = int(td.total_seconds())
    prefix = "in " if s < 0 else ""
    s = abs(s)
    if s < 60:
        return f"{prefix}{s}s"
    if s < 3600:
        return f"{prefix}{s // 60}m"
    if s < 86400:
        return f"{prefix}{s // 3600}h {(s % 3600) // 60}m"
    return f"{prefix}{s // 86400}d {(s % 86400) // 3600}h"


def color(text: str, code: str) -> str:
    """
    ANSI color codes. Si stdout no es TTY (caso: cron, pipe), devuelve el
    texto sin codigos para que los logs queden limpios.
    """
    if not sys.stdout.isatty():
        return text
    codes = {
        "green": "\033[32m",
        "red": "\033[31m",
        "yellow": "\033[33m",
        "cyan": "\033[36m",
        "bold": "\033[1m",
        "dim": "\033[2m",
        "reset": "\033[0m",
    }
    return f"{codes.get(code, '')}{text}{codes['reset']}"


def check_mark(ok: bool) -> str:
    """Marca visual de OK/FAIL."""
    return color("✓", "green") if ok else color("✗", "red")


# -- Freshness de tablas ---------------------------------------------------

# Tablas criticas del bot y la columna a usar para chequear freshness.
# Usamos `created_at` cuando esta disponible (es cuando se INSERTO la fila en
# la DB), NO `timestamp` (que en funding_rates esta en el futuro). El where
# extra es para filtrar candles a timeframe 1h.
CRITICAL_TABLES = {
    "funding_rates":   {"col": "created_at", "where": ""},
    "open_interest":   {"col": "created_at", "where": ""},
    "candles":         {"col": "created_at", "where": "WHERE timeframe = '1h'"},
    "signal_rankings": {"col": "created_at", "where": ""},
}


@dataclass
class TableFreshness:
    """Estado de freshness de una tabla."""
    table: str
    last_insert: datetime | None
    age: timedelta | None

    @property
    def age_human(self) -> str:
        if self.age is None:
            return "(empty)"
        return format_age(self.age)

    @property
    def is_empty(self) -> bool:
        return self.last_insert is None


async def get_table_freshness(table: str) -> TableFreshness:
    """
    Devuelve TableFreshness para una tabla. La tabla debe estar en CRITICAL_TABLES.

    Usa la columna correcta segun el dict (created_at vs timestamp).

    Seguridad (29/05/2026): el SQL se construye con f-string porque psycopg
    no permite parametrizar nombres de tabla ni de columna. Para que sea seguro,
    `table`, `spec['col']` y `spec['where']` se validan contra CRITICAL_TABLES
    (allowlist hardcoded). Si en el futuro este patron se extiende a tablas
    venidas de input externo, hay que cambiarlo a psycopg.sql.Identifier para
    escape correcto.
    """
    if table not in CRITICAL_TABLES:
        raise ValueError(
            f"Tabla {table!r} no esta en CRITICAL_TABLES. "
            f"Tablas validas: {list(CRITICAL_TABLES)}"
        )

    spec = CRITICAL_TABLES[table]
    # Validacion paranoica: confirmar que col y where vienen del dict y no fueron
    # mutados con strings raros. Si alguien copia esta funcion para tomar input
    # externo, esta validacion lo fuerza a usar el allowlist.
    if not _is_safe_sql_identifier(spec["col"]):
        raise ValueError(f"Columna inesperada {spec['col']!r} en CRITICAL_TABLES")
    if not _is_safe_sql_where_clause(spec["where"]):
        raise ValueError(f"WHERE clause inesperada {spec['where']!r} en CRITICAL_TABLES")

    row = await db.fetch_one(
        f"SELECT MAX({spec['col']}) AS last FROM {table} {spec['where']}",
    )
    last = row["last"] if row and row["last"] else None

    age = (datetime.now(UTC) - last) if last else None
    return TableFreshness(table=table, last_insert=last, age=age)


def _is_safe_sql_identifier(s: str) -> bool:
    """Solo letras, numeros y underscore. Mata cualquier intento de inyeccion."""
    return bool(s) and all(c.isalnum() or c == "_" for c in s)


def _is_safe_sql_where_clause(s: str) -> bool:
    """WHERE valido del allowlist: vacio o empieza con WHERE y solo tiene caracteres seguros."""
    if s == "":
        return True
    if not s.upper().startswith("WHERE "):
        return False
    # Solo permitimos caracteres de WHERE simples (sin subqueries, comments, etc).
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_ =<>!()'.")
    return all(c in allowed for c in s)


async def get_all_table_freshness() -> dict[str, TableFreshness]:
    """Devuelve {tabla: TableFreshness} para todas las criticas."""
    return {tbl: await get_table_freshness(tbl) for tbl in CRITICAL_TABLES}
