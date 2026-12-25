"""llm_intereses: lo que paga la cartera 6 por la plata prestada (EXP-06)

Una fila por cobro (cada hora, y antes de cada orden o liquidación), con la deuda
de ese momento y los segundos que se cobraron. Es parte de la contabilidad: el
efectivo de la cartera 6 se reconstruye con llm_trades MENOS la suma de esta
tabla, así que un reinicio no pierde ni duplica intereses.

Se escriben también los cobros de $0 (sin deuda): la última fila marca hasta
cuándo se cobró. Sin eso, después de un reinicio no se sabría desde cuándo
contar, y se cobraría la deuda de hoy por días en que no la hubo.

Revision ID: c8d9e0f1a2b3
Revises: b7c8d9e0f1a2
Create Date: 2026-11-16
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c8d9e0f1a2b3"
down_revision: Union[str, Sequence[str], None] = "b7c8d9e0f1a2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "llm_intereses",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("variante", sa.Text, nullable=False),
        sa.Column("deuda_usd", sa.Numeric, nullable=False),
        sa.Column("segundos", sa.Numeric, nullable=False),
        sa.Column("tasa_anual", sa.Numeric, nullable=False),
        sa.Column("usd", sa.Numeric, nullable=False),
    )
    op.create_index("idx_llm_intereses_variante_ts", "llm_intereses",
                    ["variante", "timestamp"])


def downgrade() -> None:
    op.drop_index("idx_llm_intereses_variante_ts", table_name="llm_intereses")
    op.drop_table("llm_intereses")
