"""Unit tests for M6i Ingestion job: repeatable without duplicates and snapshot >= 1500 cards."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from jobs.ingestion.ingest import (
    DEFAULT_SNAPSHOT_PATH,
    fetch_live_cards_from_scouts,
    load_snapshot_cards,
)
from services.kb.src.db import CardRecord, ChunkRecord, IngestionRunRecord, KBBase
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

    # Verify DB metadata consistency, chunk-to-card traceability, and ingestion_runs rows
    from sqlalchemy import select

    with factory() as verify_sess:
        db_cards = verify_sess.execute(select(CardRecord)).scalars().all()
        db_chunks = verify_sess.execute(select(ChunkRecord)).scalars().all()
        db_runs = verify_sess.execute(select(IngestionRunRecord)).scalars().all()

        assert len(db_cards) == len(cards)
        assert len(db_chunks) >= len(cards)
        card_ids = {c.id for c in db_cards}
        for ch in db_chunks:
            assert ch.card_id in card_ids
            assert ch.chunk_id.startswith(f"{ch.card_id}#c")
        assert len(db_runs) == 2
        runs_by_id = {r.run_id: r for r in db_runs}
        assert runs_by_id["run_1"].added == len(cards)
        assert runs_by_id["run_1"].dropped == 0
        assert runs_by_id["run_2"].added == 0
        assert runs_by_id["run_2"].dropped == len(cards)

    KBBase.metadata.drop_all(engine)
    engine.dispose()


def test_live_scouts_fetch_helper(monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    from datetime import date

    import httpx

    cards = load_snapshot_cards(DEFAULT_SNAPSHOT_PATH)[:3]
    payload_cards = [json.loads(c.model_dump_json()) for c in cards]

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/scout"
        return httpx.Response(200, json={"cards": payload_cards, "fetched": len(payload_cards), "errors": []})

    orig_client = httpx.AsyncClient

    def _patched_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.MockTransport(handler)
        return orig_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _patched_client)
    collected = asyncio.run(fetch_live_cards_from_scouts("http://scouts:8004", ["hackernews"], limit_per_source=3))
    assert len(collected) == 3
    assert all(c.fetched_at <= date.today() for c in collected)
