"""Alembic environment configuration for M6 Knowledge Base."""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.kb.src.db import KBBase

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = KBBase.metadata
KB_TABLES = set(target_metadata.tables.keys())


def _include_object(obj, name, type_, reflected, compare_to) -> bool:
    if type_ == "table":
        return name in KB_TABLES
    return True


def _sync_database_url() -> str:
    raw_url = os.getenv(
        "KB_DATABASE_URL",
        os.getenv(
            "DATABASE_URL",
            config.get_main_option(
                "sqlalchemy.url",
                "postgresql+asyncpg://postgres:postgres@localhost:5432/ideavalidator",
            ),
        ),
    )
    if raw_url.startswith("postgresql+asyncpg://"):
        return raw_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql+psycopg2://", 1)
    return raw_url


def run_migrations_offline() -> None:
    context.configure(
        url=_sync_database_url(),
        target_metadata=target_metadata,
        version_table="alembic_version_kb",
        include_object=_include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _sync_database_url()
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table="alembic_version_kb",
            include_object=_include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
