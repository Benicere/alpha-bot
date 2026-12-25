"""baseline schema

Aplica el schema completo desde sql/schema.sql.

Esta migración representa el estado del schema cuando Alembic se introdujo al proyecto
(30/04/2026). Todo cambio de schema posterior se hace como migración nueva, NO editando
sql/schema.sql ni este archivo.

Para correr contra la DB local:
    .venv/Scripts/python.exe -m alembic upgrade head

Para correr contra el VPS (necesita túnel SSH activo):
    ALEMBIC_TARGET=vps .venv/Scripts/python.exe -m alembic upgrade head

Si la DB ya tiene las tablas (caso normal en VPS y local hoy), correr esto en su lugar
para marcar la migración como aplicada sin re-ejecutarla:
    .venv/Scripts/python.exe -m alembic stamp head

Revision ID: b8914ae4558c
Revises:
Create Date: 2026-04-30 21:54:45.024971
"""

from pathlib import Path
from typing import Sequence, Union

from alembic import op


revision: str = "b8914ae4558c"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_FILE = PROJECT_ROOT / "sql" / "schema.sql"


def upgrade() -> None:
    """Aplica sql/schema.sql en su totalidad."""
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    op.execute(schema_sql)


def downgrade() -> None:
    """No hay downgrade desde baseline. Si querés tirar la DB, usá DROP DATABASE."""
    raise NotImplementedError(
        "Downgrade desde baseline no soportado. Recreá la DB desde cero si necesitás "
        "borrar todo."
    )
