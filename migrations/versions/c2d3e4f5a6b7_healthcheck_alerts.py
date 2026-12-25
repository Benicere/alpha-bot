"""healthcheck_alerts table

Tabla para evitar spam de alertas del healthcheck (tools/ops/healthcheck.py).

Cada alerta se identifica por (alert_key) — un slug estable como
'stale_open_interest' o 'process_down'. Cuando se manda una alerta, se inserta
un row. La proxima vez que el healthcheck quiera mandar la misma alerta, mira
si hay row reciente (dentro del cooldown) y si lo hay, no manda.

Revision ID: c2d3e4f5a6b7
Revises: a1b2c3d4e5f6
Create Date: 2026-05-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c2d3e4f5a6b7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "healthcheck_alerts",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("alert_key", sa.String(length=64), nullable=False),
        sa.Column("alerted_at", sa.TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("NOW()")),
        sa.Column("details", sa.Text(), nullable=True),
    )
    op.create_index(
        "idx_healthcheck_alerts_key_ts",
        "healthcheck_alerts",
        ["alert_key", "alerted_at"],
        postgresql_using="btree",
    )


def downgrade() -> None:
    op.drop_index("idx_healthcheck_alerts_key_ts", table_name="healthcheck_alerts")
    op.drop_table("healthcheck_alerts")
