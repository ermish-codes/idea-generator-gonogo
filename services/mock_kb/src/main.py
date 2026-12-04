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

import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.evidence import EvidenceItem

STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "a",
        "an",
        "is",
        "of",
        "to",
        "in",
        "for",
        "and",
        "or",
        "on",
        "at",
        "by",
        "with",
        "from",
        "this",
        "that",
    }
)
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _load_cards() -> list[dict[str, Any]]:
    raw_path = os.getenv(
        "MOCK_CARDS_PATH", str(_REPO_ROOT / "fixtures" / "mock_cards.json")
    )
    data = json.loads(Path(raw_path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise TypeError("mock_cards.json must contain a JSON array")
    return [dict(item) for item in data]


CARDS: list[dict[str, Any]] = _load_cards()


def _tokenize(text: str) -> set[str]:
    return {
        tok
        for tok in _TOKEN_RE.findall(text.lower())
        if tok not in STOPWORDS
    }


def _first_sentence(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", stripped, maxsplit=1)
    return parts[0]


class SearchFilters(BaseModel):
    """Optional filters for mock KB search."""

    source: str | None = None
    niche: str | None = None
    date_from: date | None = None
    date_to: date | None = None


class SearchRequest(BaseModel):
    """Request body for POST /search."""

    query: str
    filters: SearchFilters = Field(default_factory=SearchFilters)
    top_k: int = Field(default=10, ge=1, le=100)


class SearchResponse(BaseModel):
    """Response body for POST /search."""

    items: list[EvidenceItem]
    scores: list[float]


app = FastAPI(title="Dev Mock Knowledge Base (NOT M6)", version="0.1.0-dev")


@app.post("/search", response_model=SearchResponse)
def search_cards(req: SearchRequest) -> SearchResponse:
    """Naive keyword-overlap search over fixtures/mock_cards.json."""
    query_tokens = _tokenize(req.query)
    if not query_tokens:
        return SearchResponse(items=[], scores=[])

    scored: list[tuple[float, dict[str, Any]]] = []
    for card in CARDS:
        if req.filters.source and card.get("source") != req.filters.source:
            continue
        if req.filters.niche and req.filters.niche not in card.get("niche_tags", []):
            continue
        pub_raw = card.get("published_at")
        if pub_raw and (req.filters.date_from or req.filters.date_to):
            pub_date = date.fromisoformat(str(pub_raw))
            if req.filters.date_from and pub_date < req.filters.date_from:
                continue
            if req.filters.date_to and pub_date > req.filters.date_to:
                continue

        combined = " ".join(
            [
                str(card.get("name", "")),
                str(card.get("summary", "")),
                str(card.get("problem", "")),
                str(card.get("text", "")),
            ]
        )
        card_tokens = _tokenize(combined)
        overlap = len(query_tokens & card_tokens) / len(query_tokens)
        if overlap > 0.0:
            scored.append((round(overlap, 4), card))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    top = scored[: req.top_k]

    today = date.today()
    items = [
        EvidenceItem(
            evidence_id=f"{card['id']}#c0",
            card_id=str(card["id"]),
            quote=_first_sentence(str(card.get("text", ""))),
            source=str(card.get("source", "unknown")),
            url=str(card.get("url", "")),
            retrieved_at=today,
        )
        for _, card in top
    ]
    scores = [score for score, _ in top]
    return SearchResponse(items=items, scores=scores)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    """Readiness probe."""
    return {"status": "ready"}
