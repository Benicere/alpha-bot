"""carry_positions table

Tabla de la estrategia carry delta-neutral (EXP-03, implementada el 13/06/2026).

Cada row es una posición delta-neutral: long spot + short perp del mismo par,
abierta por su carry de funding. A diferencia de `trades` (estrategia de funding
mean reversion, dirección + SL/TP), acá:
- NO hay SL/TP ni dirección: la posición es neutral y se mantiene mientras el
  carry sea positivo.
- El PnL se acumula settlement a settlement (funding cobrado), no de un golpe
  al cerrar. La columna funding_collected_usd se actualiza cada cobro.
- entry_cost_usd / exit_cost_usd: las medias rotaciones (fees de las 2 patas).

Tabla separada de `trades` a propósito (Mandamiento 1 "una cosa, un lugar" +
Mandamiento 3 "una responsabilidad"): mezclar dos estrategias con semánticas
distintas en una sola tabla obligaría a columnas nullables que mienten.

Revision ID: e4f5a6b7c8d9
Revises: d3e4f5a6b7c8
Create Date: 2026-06-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4f5a6b7c8d9"
down_revision: Union[str, Sequence[str], None] = "d3e4f5a6b7c8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "carry_positions",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("entry_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("exit_time", sa.TIMESTAMP(timezone=True), nullable=True),
        # Precios de las dos patas al abrir (spot y perp; en delta-neutral son ~iguales).
        sa.Column("spot_entry_price", sa.Numeric(), nullable=False),
        sa.Column("perp_entry_price", sa.Numeric(), nullable=False),
        sa.Column("spot_exit_price", sa.Numeric(), nullable=True),
        sa.Column("perp_exit_price", sa.Numeric(), nullable=True),
        # Notional por pata (la mitad del capital comprometido cada una).
        sa.Column("notional_usd", sa.Numeric(), nullable=False),
        # Funding cobrado acumulado (neto: positivo = cobrado, negativo = pagado).
        sa.Column("funding_collected_usd", sa.Numeric(), nullable=False,
                  server_default=sa.text("0")),
        sa.Column("funding_settlements", sa.Integer(), nullable=False,
                  server_default=sa.text("0")),
        # Costos de rotación (fees de las 2 patas). entry = media rotación.
        sa.Column("entry_cost_usd", sa.Numeric(), nullable=False),
        sa.Column("exit_cost_usd", sa.Numeric(), nullable=True),
        # Resultado neto realizado al cerrar = funding_collected - entry - exit.
        # (La base spot-perp se asume ~0 en paper, documentado en core/live.)
        sa.Column("net_pnl_usd", sa.Numeric(), nullable=True),
        sa.Column("exit_reason", sa.Text(), nullable=True),
        sa.Column("is_paper", sa.Boolean(), nullable=False,
                  server_default=sa.text("true")),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("NOW()")),
    )
    # Una sola posición abierta a la vez en el MVP (1 par, 100% del capital),
    # pero el índice soporta histórico y futuras multi-posición.
    op.create_index(
        "idx_carry_positions_open",
        "carry_positions",
        ["exit_time"],
        postgresql_using="btree",
    )

    # Snapshots de equity del carry, para Grafana y métricas (espejo del rol de
    # portfolio_snapshots para la otra estrategia, tabla propia por la misma
    # razón de separación).
    op.create_table(
        "carry_snapshots",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("timestamp", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("equity", sa.Numeric(), nullable=False),
        sa.Column("cash", sa.Numeric(), nullable=False),
        sa.Column("held_symbol", sa.Text(), nullable=True),
        sa.Column("funding_collected_total", sa.Numeric(), nullable=False),
        sa.Column("peak_equity", sa.Numeric(), nullable=False),
        sa.Column("drawdown_pct", sa.Numeric(), nullable=False),
        sa.Column("is_paper", sa.Boolean(), nullable=False,
                  server_default=sa.text("true")),
    )


def downgrade() -> None:
    op.drop_table("carry_snapshots")
    op.drop_index("idx_carry_positions_open", table_name="carry_positions")
    op.drop_table("carry_positions")
