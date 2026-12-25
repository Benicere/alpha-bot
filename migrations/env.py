"""
Alembic environment.

Toma la conexión desde .env y la variable de entorno ALEMBIC_TARGET para elegir
contra qué DB correr las migraciones:

  ALEMBIC_TARGET=local   → localhost:5432 (default)
  ALEMBIC_TARGET=vps     → localhost:5433 (vía túnel SSH al VPS)

Uso típico:
  .venv/Scripts/python.exe -m alembic upgrade head                      # local
  ALEMBIC_TARGET=vps .venv/Scripts/python.exe -m alembic upgrade head   # VPS
"""

import os
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config, pool
from dotenv import load_dotenv

from alembic import context

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = None


def _build_db_url() -> str:
    target = os.getenv("ALEMBIC_TARGET", "local").lower()
    user = os.getenv("POSTGRES_USER", "postgres")
    password = os.getenv("POSTGRES_PASSWORD", "")
    db_name = os.getenv("POSTGRES_DB", "alpha_bot")

    if target == "vps":
        host, port = "localhost", "5433"
    elif target == "local":
        host, port = "localhost", "5432"
    else:
        raise RuntimeError(f"ALEMBIC_TARGET inválido: {target!r} (esperado: local o vps)")

    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db_name}"


def run_migrations_offline() -> None:
    url = _build_db_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _build_db_url()
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
