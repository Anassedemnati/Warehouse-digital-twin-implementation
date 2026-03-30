"""
Alembic environment configuration for WDT.

Reads DATABASE_URL from the project config and configures
the migration context for both online and offline modes.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from config import get_settings
from database.models import Base

# ── Alembic Config object ───────────────────────────────────────────────

config = context.config

# Interpret the config file for Python logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Override sqlalchemy.url with the value from our project config
settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

# MetaData for autogenerate support
target_metadata = Base.metadata


# ── Offline Migrations ──────────────────────────────────────────────────


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (emit SQL to stdout)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


# ── Online Migrations ───────────────────────────────────────────────────


def run_migrations_online() -> None:
    """Run migrations in 'online' mode (connected to the DB)."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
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
