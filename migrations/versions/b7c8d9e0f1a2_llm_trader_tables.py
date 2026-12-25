"""llm_trader: las tablas del trader DeepSeek (EXP-04)

Cinco tablas, todas con una columna `variante` (deepseek_internet,
deepseek_precio, comprar_y_esperar, azar): las cuatro carteras viven en las mismas
tablas y ninguna ve la plata de otra.

- llm_trades       cada orden de papel. FUENTE ÚNICA de la contabilidad: el
                   efectivo y las tenencias se reconstruyen sumándola (la lección
                   del carry, aplicada desde el día uno).
- llm_snapshots    el capital de cada cartera, una vez por hora (para el gráfico).
- llm_decisiones   cada decisión o intento, haya salido bien o no: estado, costo,
                   tokens, lo que buscó en internet, el modelo que contestó.
- llm_predicciones lo que dijo de cada activo: peso, tesis, y la probabilidad de
                   que suba al día siguiente, con su resolución cuando vence.
- llm_pendientes   los pesos objetivo esperando ejecutarse (ETFs: en la apertura).

Revision ID: b7c8d9e0f1a2
Revises: a6b7c8d9e0f1
Create Date: 2026-11-02
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "b7c8d9e0f1a2"
down_revision: Union[str, Sequence[str], None] = "a6b7c8d9e0f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "llm_trades",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("variante", sa.Text, nullable=False),
        sa.Column("activo", sa.Text, nullable=False),
        sa.Column("lado", sa.Text, nullable=False),            # COMPRA / VENTA
        sa.Column("usd", sa.Numeric, nullable=False),
        sa.Column("cantidad", sa.Numeric, nullable=False),
        sa.Column("precio", sa.Numeric, nullable=False),
        sa.Column("costo_usd", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("motivo", sa.Text),
        sa.Column("decision_id", sa.BigInteger),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("idx_llm_trades_variante_ts", "llm_trades", ["variante", "timestamp"])

    op.create_table(
        "llm_snapshots",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("variante", sa.Text, nullable=False),
        sa.Column("equity", sa.Numeric, nullable=False),
        sa.Column("efectivo", sa.Numeric, nullable=False),
        sa.Column("invertido", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("exposicion_pct", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("pico", sa.Numeric, nullable=False),
        sa.Column("caida_pct", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("tenencias", sa.Text),
    )
    op.create_index("idx_llm_snapshots_variante_ts", "llm_snapshots",
                    ["variante", "timestamp"])

    op.create_table(
        "llm_decisiones",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dia", sa.Date, nullable=False),              # día de Nueva York
        sa.Column("variante", sa.Text, nullable=False),
        # ok | sin_clave | clave_invalida | sin_saldo | tope_mensual
        # | tope_por_decision | respuesta_invalida | error
        sa.Column("estado", sa.Text, nullable=False),
        sa.Column("modelo", sa.Text),
        sa.Column("resumen", sa.Text),
        sa.Column("pesos", JSONB),
        sa.Column("avisos", sa.Text),
        sa.Column("costo_usd", sa.Numeric, nullable=False, server_default="0"),
        sa.Column("tokens_entrada", sa.Integer, nullable=False, server_default="0"),
        sa.Column("tokens_cache", sa.Integer, nullable=False, server_default="0"),
        sa.Column("tokens_salida", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rondas", sa.Integer, nullable=False, server_default="0"),
        sa.Column("consultas", JSONB),                          # lo que buscó y leyó
        sa.Column("duracion_s", sa.Numeric),
        sa.Column("saldo_usd", sa.Numeric),
        sa.Column("saldo_moneda", sa.Text),
        sa.Column("equity", sa.Numeric),
        sa.Column("error", sa.Text),
        sa.Column("razonamiento", sa.Text),                     # el final, recortado
    )
    op.create_index("idx_llm_decisiones_dia", "llm_decisiones", ["dia", "variante"])
    op.create_index("idx_llm_decisiones_ts", "llm_decisiones", ["timestamp"])

    op.create_table(
        "llm_predicciones",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("decision_id", sa.BigInteger, nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("variante", sa.Text, nullable=False),
        sa.Column("activo", sa.Text, nullable=False),
        sa.Column("peso", sa.Numeric, nullable=False),
        sa.Column("prob_sube", sa.Numeric, nullable=False),
        sa.Column("horizonte", sa.Text),
        sa.Column("tesis", sa.Text),
        sa.Column("cambiaria_si", sa.Text),
        sa.Column("precio_ref", sa.Numeric, nullable=False),
        sa.Column("sesion_ref", sa.Date),                       # ETFs: la sesión de referencia
        sa.Column("vence", sa.DateTime(timezone=True)),         # cripto: 24 h después
        sa.Column("precio_final", sa.Numeric),
        sa.Column("subio", sa.Boolean),
        sa.Column("resuelta_at", sa.DateTime(timezone=True)),
    )
    op.create_index("idx_llm_predicciones_decision", "llm_predicciones", ["decision_id"])
    op.create_index("idx_llm_predicciones_abiertas", "llm_predicciones", ["resuelta_at"])

    op.create_table(
        "llm_pendientes",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("creada", sa.DateTime(timezone=True), nullable=False),
        sa.Column("variante", sa.Text, nullable=False),
        sa.Column("activo", sa.Text, nullable=False),
        sa.Column("peso_objetivo", sa.Numeric, nullable=False),
        sa.Column("decision_id", sa.BigInteger),
        # pendiente | ejecutada | reemplazada
        sa.Column("estado", sa.Text, nullable=False, server_default="pendiente"),
        sa.Column("resuelta_at", sa.DateTime(timezone=True)),
    )
    op.create_index("idx_llm_pendientes_estado", "llm_pendientes", ["estado", "variante"])


def downgrade() -> None:
    op.drop_index("idx_llm_pendientes_estado", table_name="llm_pendientes")
    op.drop_table("llm_pendientes")
    op.drop_index("idx_llm_predicciones_abiertas", table_name="llm_predicciones")
    op.drop_index("idx_llm_predicciones_decision", table_name="llm_predicciones")
    op.drop_table("llm_predicciones")
    op.drop_index("idx_llm_decisiones_ts", table_name="llm_decisiones")
    op.drop_index("idx_llm_decisiones_dia", table_name="llm_decisiones")
    op.drop_table("llm_decisiones")
    op.drop_index("idx_llm_snapshots_variante_ts", table_name="llm_snapshots")
    op.drop_table("llm_snapshots")
    op.drop_index("idx_llm_trades_variante_ts", table_name="llm_trades")
    op.drop_table("llm_trades")
