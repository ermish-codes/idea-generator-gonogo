"""SQLAlchemy 2.x async ORM models and session management for M6 & M7."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JSONBType = JSONB().with_variant(JSON(), "sqlite")


class KBBase(DeclarativeBase):
    """Declarative base for Knowledge Base and Analyst tables."""


class CardRecord(KBBase):
    __tablename__ = "cards"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    one_liner: Mapped[str] = mapped_column(Text, nullable=False)
    problem: Mapped[str] = mapped_column(Text, nullable=False)
    customer: Mapped[str] = mapped_column(Text, nullable=False)
    niche: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    niche_tags: Mapped[list[str]] = mapped_column(JSONBType, nullable=False, default=list)
    stage: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    funding_usd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    published_at: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    fetched_at: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CardSourceRecord(KBBase):
    __tablename__ = "card_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    card_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cards.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    fetched_at: Mapped[date] = mapped_column(Date, nullable=False)


class ChunkRecord(KBBase):
    __tablename__ = "card_chunks"

    chunk_id: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g. card_8f21#c0
    card_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cards.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    niche: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    retrieved_at: Mapped[date] = mapped_column(Date, nullable=False)


class NicheRecord(KBBase):
    __tablename__ = "niches"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    trend_slope: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    trend_label: Mapped[str] = mapped_column(String(20), nullable=False, default="flat")
    top_tags: Mapped[list[str]] = mapped_column(JSONBType, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )


class NicheStatsRecord(KBBase):
    __tablename__ = "niche_stats"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    niche_id: Mapped[str] = mapped_column(
        String(60), ForeignKey("niches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    launches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mentions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class IngestionRunRecord(KBBase):
    __tablename__ = "ingestion_runs"

    run_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    added: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dropped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_database_url() -> str:
    return os.getenv(
        "KB_DATABASE_URL",
        os.getenv(
            "DATABASE_URL",
            "postgresql+asyncpg://postgres:postgres@localhost:5432/ideavalidator",
        ),
    )


def configure_engine(database_url: str | None = None) -> AsyncEngine:
    """Create and bind a new async SQLAlchemy engine + session factory."""
    global _engine, _session_factory
    url = database_url or get_database_url()
    kwargs: dict[str, Any] = {"future": True}
    if not url.startswith("sqlite"):
        kwargs["pool_pre_ping"] = True
    _engine = create_async_engine(url, **kwargs)
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_engine() -> AsyncEngine:
    if _engine is None:
        configure_engine()
    assert _engine is not None
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    if _session_factory is None:
        configure_engine()
    assert _session_factory is not None
    return _session_factory


async def get_kb_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async DB session."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_kb_tables() -> None:
    """Create KB tables idempotently (useful for SQLite tests and quick local startup)."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(KBBase.metadata.create_all)
