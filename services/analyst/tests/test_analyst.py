"""Unit tests for M7 Niche and Trend Analyst."""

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

from services.analyst.src.main import app, state
from services.kb.src.db import KBBase, get_kb_session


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
def analyst_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("ANALYST_AUTO_INIT", "false")
    state.gaps_cache = []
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

    async def _override() -> AsyncGenerator[Any, None]:
        sess = factory()
        asess = _SyncAsAsyncSession(sess)
        try:
            yield asess
            await asess.commit()
        except Exception:
            await asess.rollback()
            raise
        finally:
            await asess.close()

    app.dependency_overrides[get_kb_session] = _override
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    KBBase.metadata.drop_all(engine)
    engine.dispose()


def _cards_for_trends() -> list[dict[str, Any]]:
    # Rising devtools niche (1 -> 2 -> 4 mentions over 3 months) + saturated productivity niche
    cards: list[dict[str, Any]] = []
    specs = [
        ("card_d1", "FlakeSpy", "devtools", "2026-07-10", "unknown", "Flaky CI tests waste hours manually."),
        ("card_d2", "TestPulse", "devtools", "2026-08-12", "unknown", "Missing Playwright root-cause grouping."),
        ("card_d3", "CIWatch", "devtools", "2026-08-20", "launched", "Slow CI reruns hurt velocity."),
        ("card_d4", "ActionTrace", "devtools", "2026-09-04", "unknown", "Painful debugging of GitHub Actions."),
        ("card_d5", "RunGuard", "devtools", "2026-09-11", "unknown", "Manual flaky test triage is broken."),
        ("card_d6", "SpecDiff", "devtools", "2026-09-18", "launched", "CI logs lack failure diffs."),
        ("card_d7", "PyFlake", "devtools", "2026-09-25", "unknown", "Developers struggle with flaky pytest."),
        ("card_p1", "NoteBox1", "productivity", "2026-07-05", "launched", "Another markdown notes app."),
        ("card_p2", "NoteBox2", "productivity", "2026-07-15", "launched", "Simple notes and tasks."),
        ("card_p3", "NoteBox3", "productivity", "2026-08-05", "launched", "Calendar and notes clone."),
        ("card_p4", "NoteBox4", "productivity", "2026-08-15", "launched", "Markdown workspace app."),
        ("card_p5", "NoteBox5", "productivity", "2026-09-05", "launched", "Meeting notes tool."),
    ]
    for cid, name, tag, pub, stage, prob in specs:
        cards.append(
            {
                "id": cid,
                "name": name,
                "summary": prob,
                "problem": prob,
                "customer": "teams",
                "niche_tags": [tag],
                "stage": stage,
                "source": "hackernews",
                "url": f"https://example.org/{cid}",
                "published_at": pub,
                "fetched_at": date.today().isoformat(),
                "text": f"{name}: {prob}",
            }
        )
    return cards


def test_analyze_persists_niches_stats_and_gaps(analyst_client: TestClient) -> None:
    resp = analyst_client.post("/analyze", json={"cards": _cards_for_trends(), "min_cluster_size": 2})
    assert resp.status_code == 200
    body = resp.json()

    niches_by_id = {n["id"]: n for n in body["niches"]}
    assert niches_by_id["devtools"]["trend_label"] == "rising"
    assert niches_by_id["devtools"]["trend_slope"] > 0.15
    assert niches_by_id["productivity"]["trend_label"] == "saturated"

    assert len(analyst_client.get("/niches").json()) == 2
    dev_stats = analyst_client.get("/niches/devtools/stats").json()
    assert [s["month"] for s in dev_stats] == ["2026-07", "2026-08", "2026-09"]

    gaps = analyst_client.get("/gaps").json()
    assert len(gaps) >= 1
    assert gaps[0]["niche_id"] == "devtools"
    assert all("#c0" in eid for eid in gaps[0]["evidence_ids"])

    assert analyst_client.get("/health").json() == {"status": "ok"}
    assert analyst_client.get("/ready").json() == {"status": "ready"}
    assert "analyst_runs_total" in analyst_client.get("/metrics").text


def test_flat_trend_small_cluster_folding_and_empty_input(analyst_client: TestClient) -> None:
    # Empty input produces clean empty response without crashing
    r_empty = analyst_client.post("/analyze", json={"cards": [], "min_cluster_size": 2})
    assert r_empty.status_code == 200
    assert r_empty.json() == {"niches": [], "stats": [], "gaps": []}

    # Equal monthly mentions (1/mo) across 3 months without heavy launches -> "flat"
    # Plus 1 lonely fintech card folds into general-saas when min_cluster_size=2
    flat_cards: list[dict[str, Any]] = [
        {
            "id": f"card_sec_{idx}",
            "name": f"SecTool{idx}",
            "summary": "Manual RBAC debugging friction",
            "problem": "Manual RBAC debugging friction",
            "customer": "devops",
            "niche_tags": ["security"],
            "stage": "unknown",
            "source": "github",
            "url": f"https://example.org/sec/{idx}",
            "published_at": pub,
            "fetched_at": date.today().isoformat(),
            "text": "Manual RBAC debugging friction",
        }
        for idx, pub in enumerate(["2026-07-10", "2026-08-10", "2026-09-10"], start=1)
    ]
    flat_cards.append(
        {
            "id": "card_fin_solo",
            "name": "SoloTax",
            "summary": "Invoice VAT export",
            "problem": "Manual tax export",
            "customer": "freelancers",
            "niche_tags": ["fintech"],
            "stage": "unknown",
            "source": "hackernews",
            "url": "https://example.org/fin/1",
            "published_at": None,  # exercises fetched_at fallback
            "fetched_at": "2026-09-12",
            "text": "Invoice VAT tax export",
        }
    )

    resp = analyst_client.post("/analyze", json={"cards": flat_cards, "min_cluster_size": 2})
    assert resp.status_code == 200
    body = resp.json()
    niches = {n["id"]: n for n in body["niches"]}
    assert "security" in niches
    assert niches["security"]["trend_label"] == "flat"
    assert niches["security"]["trend_slope"] == 0.0
    assert "general-saas" in niches  # folded lonely fintech card
    assert niches["general-saas"]["size"] == 1
