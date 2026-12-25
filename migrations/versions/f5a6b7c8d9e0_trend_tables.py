"""trend: tablas propias de la estrategia de trend following

Tablas separadas de las de funding y carry (Mandamiento 1/3: una cosa, un
lugar). `trend_trades` es la fuente de verdad de la contabilidad: el efectivo y
las tenencias se reconstruyen sumando esa tabla, así un reinicio no puede
perder estado — la lección que dejó el bug de contabilidad del carry.

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-08-07
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f5a6b7c8d9e0"
down_revision: Union[str, Sequence[str], None] = "e4f5a6b7c8d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Cada orden ejecutada. Fuente única de la contabilidad.
    op.create_table(
        "trend_trades",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("symbol", sa.Text, nullable=False),
        sa.Column("side", sa.Text, nullable=False),           # BUY / SELL
        sa.Column("usd_amount", sa.Numeric, nullable=False),
        sa.Column("quantity", sa.Numeric, nullable=False),
        sa.Column("price", sa.Numeric, nullable=False),
        sa.Column("fee_usd", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("reason", sa.Text),
        sa.Column("is_paper", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  nullable=False, server_default=sa.func.now()),
    )
    op.create_index("idx_trend_trades_ts", "trend_trades", ["timestamp"])

    # Estado del portafolio a lo largo del tiempo (para el gráfico de equity).
    op.create_table(
        "trend_snapshots",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("equity", sa.Numeric, nullable=False),
        sa.Column("cash", sa.Numeric, nullable=False),
        sa.Column("invested_usd", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("exposure_pct", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("peak_equity", sa.Numeric, nullable=False),
        sa.Column("drawdown_pct", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("vol_scale", sa.Numeric),
        sa.Column("realized_vol", sa.Numeric),
        sa.Column("signals", sa.Text),
        sa.Column("is_paper", sa.Boolean, nullable=False, server_default=sa.true()),
    )
    op.create_index("idx_trend_snapshots_ts", "trend_snapshots", ["timestamp"])

    # La decisión de cada día, haya operado o no. Es el "historial" que se mira
    # para entender por qué el bot hizo lo que hizo.
    op.create_table(
        "trend_signals",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("signals", sa.Text),
        sa.Column("target_weights", sa.Text),
        sa.Column("vol_scale", sa.Numeric),
        sa.Column("realized_vol", sa.Numeric),
        sa.Column("equity", sa.Numeric),
        sa.Column("n_orders", sa.Integer, nullable=False, server_default="0"),
        sa.Column("reason", sa.Text),
        sa.Column("is_paper", sa.Boolean, nullable=False, server_default=sa.true()),
    )
    op.create_index("idx_trend_signals_ts", "trend_signals", ["timestamp"])


def downgrade() -> None:
    op.drop_index("idx_trend_signals_ts", table_name="trend_signals")
    op.drop_table("trend_signals")
    op.drop_index("idx_trend_snapshots_ts", table_name="trend_snapshots")
    op.drop_table("trend_snapshots")
    op.drop_index("idx_trend_trades_ts", table_name="trend_trades")
    op.drop_table("trend_trades")
