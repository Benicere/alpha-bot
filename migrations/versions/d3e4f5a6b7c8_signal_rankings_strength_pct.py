"""signal_rankings.strength_pct column

Agrega la columna strength_pct a signal_rankings. Esta columna guarda la
strength normalizada como % del maximo posible de cada lado (0..1), para que
LONG y SHORT compitan en una escala simetrica.

Background: la strength absoluta es asimetrica entre LONG y SHORT (con P15/P75
los maximos son 15 y 25 respectivamente). El sweep usa esa misma asimetria
internamente, pero la priorizacion del bot vivo necesita normalizar para no
sesgar la cola hacia SHORT solo por la escala.

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
Create Date: 2026-05-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, Sequence[str], None] = "c2d3e4f5a6b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tiene_columna() -> bool:
    """¿Ya existe la columna? Consulta el catálogo real, no adivina."""
    return bool(op.get_bind().execute(sa.text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = 'signal_rankings' AND column_name = 'strength_pct'"
    )).scalar())


def upgrade() -> None:
    # IDEMPOTENTE A PROPOSITO (arreglado 09/09/2026).
    #
    # `sql/schema.sql` —que aplica la migracion baseline— YA crea esta columna
    # (linea 134). Asi que en una base nueva esta migracion la encontraba ya
    # presente y `alembic upgrade head` moria con DuplicateColumn: el proyecto
    # NO se podia levantar desde cero.
    #
    # Nadie lo noto porque el setup documentado usa `alembic stamp` para marcar
    # migraciones como aplicadas sin ejecutarlas, y las bases que existen se
    # crearon asi. Lo encontro el primer test E2E, al construir una base limpia.
    if not _tiene_columna():
        op.add_column(
            "signal_rankings",
            sa.Column("strength_pct", sa.DOUBLE_PRECISION(), nullable=True),
        )


def downgrade() -> None:
    # Tambien tolerante: si la columna no esta, no hay nada que sacar.
    if _tiene_columna():
        op.drop_column("signal_rankings", "strength_pct")
