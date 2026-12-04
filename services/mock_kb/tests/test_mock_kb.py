"""
DEV-ONLY MOCK for M6 /search.
This is NOT the production knowledge base. The real M6 is in a separate
branch owned by the other team member. This mock exists so M3 orchestration
can be developed and tested locally without waiting for M6.
- Data source: fixtures/mock_cards.json (small hand-curated sample)
- Search: naive keyword overlap, no embeddings
- When real M6 is ready, swap M3's KB_SERVICE_URL env var — do not delete this mock, keep it for tests
"""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.mock_kb.src.main import app

client = TestClient(app)


def test_search_returns_matching_cards() -> None:
    resp = client.post("/search", json={"query": "slow export", "top_k": 5})
    assert resp.status_code == 200
    body = resp.json()
    assert 3 <= len(body["items"]) <= 5
    assert len(body["items"]) == len(body["scores"])
    assert body["scores"][0] >= body["scores"][-1]


def test_search_respects_top_k() -> None:
    resp = client.post("/search", json={"query": "slow export", "top_k": 2})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) == 2
    assert len(body["scores"]) == 2


def test_search_filters_by_source() -> None:
    resp = client.post(
        "/search",
        json={"query": "slow export", "filters": {"source": "hackernews"}, "top_k": 10},
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) >= 1
    assert all(item["source"] == "hackernews" for item in items)


def test_search_filters_by_niche() -> None:
    resp = client.post(
        "/search",
        json={"query": "slow export", "filters": {"niche": "edtech"}, "top_k": 10},
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) >= 1
    assert any(item["card_id"] == "card_mock_001" for item in items)


def test_empty_query_returns_empty() -> None:
    resp = client.post("/search", json={"query": "   ", "top_k": 5})
    assert resp.status_code == 200
    assert resp.json() == {"items": [], "scores": []}
