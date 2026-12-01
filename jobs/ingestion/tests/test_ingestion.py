"""Unit tests for M6i Ingestion job: repeatable without duplicates and snapshot >= 1500 cards."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from jobs.ingestion.ingest import DEFAULT_SNAPSHOT_PATH, load_snapshot_cards
from services.kb.src.db import KBBase
from services.kb.src.main import state, upsert_cards_into_kb


class _SyncAsAsyncSession:
    def __init__(self, sync_session: Any) -> None:
        self._session = sync_session

    def add(self, instance: object) -> None:
        self._session.add(instance)

    async def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        return self._session.execute(statement, *args, **kwargs)

    async def flush(self) -> None:
        self._session.flush()

    async def commit(self) -> None:
        self._session.commit()


def test_snapshot_meets_1500_cards_and_3_sources() -> None:
    cards = load_snapshot_cards(DEFAULT_SNAPSHOT_PATH)
    assert len(cards) >= 1500, f"Expected >= 1500 cards, got {len(cards)}"
    sources = {c.source for c in cards}
    assert len(sources) >= 3, f"Expected >= 3 sources, got {sources}"


def test_ingestion_is_repeatable_without_duplicates() -> None:
    cards = load_snapshot_cards(DEFAULT_SNAPSHOT_PATH)[:25]
    state.retriever.reset()
    engine: Engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection: Any, _rec: Any) -> None:
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    KBBase.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    async def _run() -> tuple[int, int, int, int]:
        sess = _SyncAsAsyncSession(factory())
        r1 = await upsert_cards_into_kb(cards, sess, run_id="run_1", source_label="snapshot")  # type: ignore[arg-type]
        await sess.commit()
        r2 = await upsert_cards_into_kb(cards, sess, run_id="run_2", source_label="snapshot")  # type: ignore[arg-type]
        await sess.commit()
        return r1.added, r1.dropped, r2.added, r2.dropped

    added1, dropped1, added2, dropped2 = asyncio.run(_run())
    assert added1 == len(cards)
    assert dropped1 == 0
    assert added2 == 0
    assert dropped2 == len(cards)
    KBBase.metadata.drop_all(engine)
    engine.dispose()
