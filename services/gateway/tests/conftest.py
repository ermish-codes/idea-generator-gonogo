"""Shared pytest fixtures for gateway unit and integration tests."""

from __future__ import annotations

import sys
from collections.abc import AsyncGenerator, Generator
from pathlib import Path
from typing import Any

import fakeredis.aioredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.gateway.src.cache.redis_client import set_redis_client
from services.gateway.src.db.models import Base
from services.gateway.src.db.session import get_session
from services.gateway.src.main import app


class _SyncAsAsyncSession:
    """Minimal async wrapper around a sync SQLAlchemy Session for SQLite tests."""

    def __init__(self, sync_session: Session) -> None:
        self._session = sync_session

    def add(self, instance: object) -> None:
        self._session.add(instance)

    async def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        return self._session.execute(statement, *args, **kwargs)

    async def flush(self) -> None:
        self._session.flush()

    async def commit(self) -> None:
        self._session.commit()

    async def rollback(self) -> None:
        self._session.rollback()

    async def refresh(self, instance: object) -> None:
        self._session.refresh(instance)

    async def close(self) -> None:
        self._session.close()


@pytest.fixture()
def sqlite_engine() -> Generator[Engine, None, None]:
    """Create an in-memory SQLite engine with foreign keys enabled."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def fake_redis() -> Generator[fakeredis.aioredis.FakeRedis, None, None]:
    """Provide an isolated fakeredis async client."""
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    set_redis_client(client)  # type: ignore[arg-type]
    yield client
    set_redis_client(None)


@pytest.fixture()
def client(
    sqlite_engine: Engine,
    fake_redis: fakeredis.aioredis.FakeRedis,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by in-memory SQLite and fakeredis."""
    _ = fake_redis
    monkeypatch.setenv("ORCHESTRATOR_URL", "http://localhost:8003")
    session_factory = sessionmaker(bind=sqlite_engine, expire_on_commit=False)

    async def _override_get_session() -> AsyncGenerator[Any, None]:
        sync_sess = session_factory()
        async_sess = _SyncAsAsyncSession(sync_sess)
        try:
            yield async_sess
            await async_sess.commit()
        except Exception:
            await async_sess.rollback()
            raise
        finally:
            await async_sess.close()

    app.dependency_overrides[get_session] = _override_get_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
