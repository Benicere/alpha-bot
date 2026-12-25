"""slo_samples: la tabla de metricas de los SLOs

Una sola tabla, angosta, para las cuatro metricas de docs/slos.md. Sin Prometheus.

POR QUE POSTGRES Y NO PROMETHEUS (decision del 09/09/2026, justificada por costo
de mantenimiento y no por potencia):

Prometheus es mejor herramienta. Tambien es otro contenedor que levantar, otra
config que mantener, otro sistema de alertas que aprender, y otro proceso que
puede caerse en un VPS de 961 MB donde el bot ya usa 356.

Este bot decide UNA vez por dia y toma un snapshot por hora. Son ~30 muestras
diarias. Postgres ya esta, Grafana ya esta conectado, las migraciones ya estan
versionadas: instrumentar aca cuesta una tabla y cero infraestructura nueva.

La regla que se aplico: elegir por lo que cuesta mantenerlo, no por lo potente
que es. Si algun dia el volumen crece dos ordenes de magnitud, se migra — y para
entonces habra datos que justifiquen la decision en vez de suposiciones.

DISENO: tabla angosta (metrica, valor, etiqueta) en vez de una columna por
metrica. Agregar una metrica nueva no necesita migracion, y las consultas de
Grafana son un GROUP BY. Con este volumen, la eficiencia de una tabla ancha no
compra nada.

Revision ID: a6b7c8d9e0f1
Revises: f5a6b7c8d9e0
Create Date: 2026-09-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a6b7c8d9e0f1"
down_revision: Union[str, Sequence[str], None] = "f5a6b7c8d9e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "slo_samples",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        # Que se midio. Los nombres viven en src/utils/metricas.py como
        # constantes, no como strings sueltos regados por el codigo.
        sa.Column("metrica", sa.Text, nullable=False),
        sa.Column("valor", sa.Float, nullable=False),
        # Contexto opcional: el simbolo, el tipo de error, la operacion.
        sa.Column("etiqueta", sa.Text),
        sa.Column("is_paper", sa.Boolean, nullable=False, server_default=sa.true()),
    )
    # El acceso siempre es "esta metrica, en esta ventana de tiempo": es lo que
    # hacen los paneles y las alertas.
    op.create_index("ix_slo_samples_metrica_ts", "slo_samples",
                    ["metrica", "timestamp"])


def downgrade() -> None:
    op.drop_index("ix_slo_samples_metrica_ts", table_name="slo_samples")
    op.drop_table("slo_samples")
