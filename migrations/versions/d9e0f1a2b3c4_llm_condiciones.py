"""llm_condiciones: ¿DeepSeek hace lo que escribe? (pestaña Coherencia, 21/11/2026)

Cada predicción de una cartera de DeepSeek trae un "cambiaría si": la condición que
la haría cambiar de idea sobre ese activo. Nadie la revisaba. Esta tabla guarda,
para cada predicción, si esa condición se cumplió antes de su decisión siguiente
sobre el mismo activo (lo juzga un revisor que NO ve qué hizo después), qué
prometía hacer con el peso, y si lo hizo (eso lo calcula el código, no el revisor).

Una fila por predicción (`prediccion_id` único): correr el revisor dos veces no
duplica nada. La escribe solo tools/ops/revisar_condiciones.py. Ninguna cartera
la lee: lo que dice acá no vuelve nunca a DeepSeek, así que no toca EXP-04/05/06.

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
Create Date: 2026-11-21
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d9e0f1a2b3c4"
down_revision: str | Sequence[str] | None = "c8d9e0f1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "llm_condiciones",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("prediccion_id", sa.BigInteger, nullable=False, unique=True),
        sa.Column("siguiente_id", sa.BigInteger, nullable=False),   # la predicción que sigue
        sa.Column("variante", sa.Text, nullable=False),
        sa.Column("activo", sa.Text, nullable=False),
        sa.Column("dia", sa.Date, nullable=False),                  # día de Nueva York
        sa.Column("peso_antes", sa.Numeric, nullable=False),
        sa.Column("peso_despues", sa.Numeric, nullable=False),
        sa.Column("cambio_precio", sa.Numeric),                     # fracción: 0.02 = +2%
        sa.Column("cambio", sa.Boolean, nullable=False),            # movió el peso >= umbral
        sa.Column("se_cumplio", sa.Text, nullable=False),           # si | no | no_se_sabe
        sa.Column("rama", sa.Text),                                 # la parte que se cumplió
        sa.Column("direccion", sa.Text, nullable=False),            # sube_peso | baja_peso | sin_cambio | no_dice
        sa.Column("actuo", sa.Text, nullable=False),                # si | no | al_reves | no_aplica
        sa.Column("explicacion", sa.Text),
        sa.Column("modelo", sa.Text),
        sa.Column("costo_usd", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.create_index("idx_llm_condiciones_variante_dia", "llm_condiciones",
                    ["variante", "dia"])


def downgrade() -> None:
    op.drop_index("idx_llm_condiciones_variante_dia", table_name="llm_condiciones")
    op.drop_table("llm_condiciones")
