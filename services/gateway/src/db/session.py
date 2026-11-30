"""Async SQLAlchemy engine, sessionmaker, and FastAPI session dependency."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

DEFAULT_DATABASE_URL = (
    "postgresql+asyncpg://postgres:postgres@localhost:5432/ideavalidator"
)


def get_database_url() -> str:
    """Read DATABASE_URL from environment with asyncpg default."""
    return os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)


def create_engine_and_sessionmaker(
    database_url: str | None = None,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Create an async engine and sessionmaker for the given URL."""
    url = database_url or get_database_url()
    eng = create_async_engine(url, pool_pre_ping=True)
    maker = async_sessionmaker(bind=eng, expire_on_commit=False, class_=AsyncSession)
    return eng, maker


engine, async_session_maker = create_engine_and_sessionmaker()


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an AsyncSession; commit on success, roll back on exception."""
    async with async_session_maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
