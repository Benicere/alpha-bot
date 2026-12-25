"""trades.leverage nullable

El bot ya no usa leverage (estrategia de funding mean reversion, no apalancamiento).
El codigo dejo de escribir la columna en el INSERT, pero conservamos los datos
historicos (Mandamiento 11: antes de borrar, archivar).

Esta migracion hace la columna nullable para permitir INSERTs sin pasarla, y le
baja el default a NULL para que los nuevos trades no escriban un 1.0 que ya no
representa ninguna decision real.

Los trades historicos mantienen su leverage=1.0 registrado.

Revision ID: a1b2c3d4e5f6
Revises: b8914ae4558c
Create Date: 2026-05-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "b8914ae4558c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Hacemos la columna nullable y le sacamos el default
    op.alter_column(
        "trades",
        "leverage",
        existing_type=sa.DOUBLE_PRECISION(),
        nullable=True,
        server_default=None,
    )


def downgrade() -> None:
    # Restaurar NOT NULL DEFAULT 1.0. Si hay rows con NULL, los rellenamos
    # antes para no romper el constraint.
    op.execute("UPDATE trades SET leverage = 1.0 WHERE leverage IS NULL")
    op.alter_column(
        "trades",
        "leverage",
        existing_type=sa.DOUBLE_PRECISION(),
        nullable=False,
        server_default=sa.text("1.0"),
    )
