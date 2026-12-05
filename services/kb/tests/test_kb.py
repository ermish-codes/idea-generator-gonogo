"""Unit tests for M6 Knowledge Base: dedupe, chunking with card_id, hybrid search, filters, coverage."""

from __future__ import annotations

import sys
from collections.abc import AsyncGenerator, Generator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.kb.src.db import KBBase, get_kb_session
from services.kb.src.main import app, state


class _SyncAsAsyncSession:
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

    async def close(self) -> None:
        self._session.close()


@pytest.fixture()
def kb_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("KB_AUTO_INIT", "false")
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

    async def _override_session() -> AsyncGenerator[Any, None]:
        sess = factory()
        async_sess = _SyncAsAsyncSession(sess)
        try:
            yield async_sess
            await async_sess.commit()
        except Exception:
            await async_sess.rollback()
            raise
        finally:
            await async_sess.close()

    app.dependency_overrides[get_kb_session] = _override_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    KBBase.metadata.drop_all(engine)
    engine.dispose()


def _sample_cards() -> list[dict[str, Any]]:
    return [
        {
            "id": "card_ci01",
            "name": "FlakeGuard",
            "summary": "Detect flaky Playwright tests in GitHub Actions",
            "problem": "CI pipelines waste minutes rerunning flaky Playwright suites.",
            "customer": "DevOps and QA engineers",
            "niche_tags": ["devtools", "ci"],
            "stage": "launched",
            "source": "hackernews",
            "url": "https://news.ycombinator.com/item?id=9001",
            "published_at": "2026-09-15",
            "fetched_at": date.today().isoformat(),
            "text": "FlakeGuard groups flaky Playwright CI failures in GitHub Actions logs. " * 8,
        },
        {
            "id": "card_db02",
            "name": "LitestreamDiff",
            "summary": "Zero-downtime SQLite schema diff tool",
            "problem": "SQLite table rebuilds are risky in production.",
            "customer": "Indie backend developers",
            "niche_tags": ["devtools", "database"],
            "stage": "seed",
            "source": "github",
            "url": "https://github.com/acme/litestream-diff",
            "published_at": "2026-05-10",
            "fetched_at": date.today().isoformat(),
            "text": "LitestreamDiff generates safe SQLite schema migrations locally.",
        },
        {
            "id": "card_ed03",
            "name": "LabRubricAI",
            "summary": "Bilingual rubric grading for CS labs",
            "problem": "University TAs spend hours grading handwritten lab sheets.",
            "customer": "University CS instructors",
            "niche_tags": ["edtech"],
            "stage": "unknown",
            "source": "reddit",
            "url": "https://www.reddit.com/r/SideProject/comments/xyz/labrubric/",
            "published_at": "2026-10-01",
            "fetched_at": date.today().isoformat(),
            "text": "TAs ask for fast bilingual CS lab rubric grading tools.",
        },
    ]


def test_upsert_dedupes_and_preserves_card_id_in_chunks(kb_client: TestClient) -> None:
    cards = _sample_cards()
    r1 = kb_client.post("/cards/upsert", json={"cards": cards, "source": "mixed"})
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["added"] == 3
    assert body1["dropped"] == 0
    assert body1["chunks_indexed"] >= 4  # FlakeGuard text spans >1 chunk

    # Re-ingesting identical URLs is repeatable without duplicates
    r2 = kb_client.post("/cards/upsert", json={"cards": cards, "source": "mixed"})
    assert r2.status_code == 200
    assert r2.json()["added"] == 0
    assert r2.json()["dropped"] == 3


def test_hybrid_search_filters_and_citation_ids(kb_client: TestClient) -> None:
    kb_client.post("/cards/upsert", json={"cards": _sample_cards()})

    # Exact product name match + citation id format card_xxxx#cN
    res = kb_client.post("/search", json={"query": "LitestreamDiff SQLite", "top_k": 3})
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) >= 1
    assert items[0]["card_id"] == "card_db02"
    assert items[0]["evidence_id"].startswith("card_db02#c")

    # Source + date filters
    filtered = kb_client.post(
        "/search",
        json={
            "query": "grading labs",
            "filters": {"source": "reddit", "niche": "edtech", "date_from": "2026-09-01"},
            "top_k": 5,
        },
    )
    assert filtered.status_code == 200
    f_items = filtered.json()["items"]
    assert len(f_items) == 1
    assert f_items[0]["card_id"] == "card_ed03"


def test_coverage_and_card_lookup_and_probes(kb_client: TestClient) -> None:
    kb_client.post("/cards/upsert", json={"cards": _sample_cards()})

    cov = kb_client.get("/coverage")
    assert cov.status_code == 200
    assert cov.json()["total_cards"] == 3
    assert cov.json()["by_source"] == {"hackernews": 1, "github": 1, "reddit": 1}

    card = kb_client.get("/cards/card_ci01")
    assert card.status_code == 200
    assert card.json()["name"] == "FlakeGuard"

    assert kb_client.get("/health").json() == {"status": "ok"}
    assert kb_client.get("/ready").json() == {"status": "ready"}
    assert "kb_search_requests_total" in kb_client.get("/metrics").text


def test_vector_store_collection_env_and_rerank_toggle(
    kb_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from services.kb.src.vector_store import VectorStore

    monkeypatch.setenv("QDRANT_COLLECTION", "idea_cards")
    vs = VectorStore(qdrant_url="")
    assert vs.collection_name == "idea_cards"

    kb_client.post("/cards/upsert", json={"cards": _sample_cards()})
    items_no_rerank, _ = asyncio.run(
        state.retriever.search("Playwright CI flaky", top_k=3, mode="hybrid", rerank=False)
    )
    items_reranked, _ = asyncio.run(
        state.retriever.search("Playwright CI flaky", top_k=3, mode="hybrid", rerank=True)
    )
    assert items_no_rerank and items_reranked
    assert items_reranked[0].card_id == "card_ci01"


def test_search_rejects_empty_and_irrelevant_queries_without_fallback(kb_client: TestClient) -> None:
    import asyncio

    kb_client.post("/cards/upsert", json={"cards": _sample_cards()})

    # Empty / punctuation-only query must return [] instead of arbitrary fallback chunks
    empty_items, empty_scores = asyncio.run(state.retriever.search("   !!!   ", top_k=3, mode="hybrid"))
    assert empty_items == []
    assert empty_scores == []

    # Unrelated query with no lexical/vector match must be rejected cleanly
    unmatched_items, unmatched_scores = asyncio.run(
        state.retriever.search("xylophone quantum sourdough", top_k=3, mode="hybrid")
    )
    assert unmatched_items == []
    assert unmatched_scores == []

    # Strict min_score rejects weak matches
    weak_items, weak_scores = asyncio.run(
        state.retriever.search("Playwright", top_k=3, mode="hybrid", min_score=999.0)
    )
    assert weak_items == []
    assert weak_scores == []
