"""FastAPI application for M6 Knowledge Base (RAG)."""

from __future__ import annotations

import os
import sys
import uuid
from collections import Counter as PyCounter
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

import httpx
from fastapi import Depends, FastAPI, HTTPException, Response, status
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.evidence import EvidenceItem
from schemas.idea_card import IdeaCard
from services.kb.src.db import (
    CardRecord,
    CardSourceRecord,
    ChunkRecord,
    IngestionRunRecord,
    get_kb_session,
    get_session_factory,
    init_kb_tables,
)
from services.kb.src.embeddings import chunk_card_text
from services.kb.src.search import HybridRetriever
from services.kb.src.vector_store import VectorStore

KB_SEARCH_TOTAL = Counter("kb_search_requests_total", "Total M6 /search requests", ["mode"])
KB_SEARCH_LATENCY = Histogram("kb_search_latency_seconds", "Latency of M6 /search in seconds")
KB_CARDS_GAUGE = Gauge("kb_cards_total", "Total IdeaCards indexed in M6")
KB_CHUNKS_GAUGE = Gauge("kb_chunks_total", "Total chunks indexed in M6")


class SearchFilters(BaseModel):
    source: str | None = None
    niche: str | None = None
    date_from: date | None = None
    date_to: date | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    top_k: int = Field(default=8, ge=1, le=50)
    mode: str = Field(default="hybrid")


class SearchResponse(BaseModel):
    items: list[EvidenceItem]
    scores: list[float]


class UpsertCardsRequest(BaseModel):
    cards: list[IdeaCard]
    run_id: str | None = None
    source: str = "mixed"


class UpsertCardsResponse(BaseModel):
    run_id: str
    added: int
    dropped: int
    chunks_indexed: int


class CoverageResponse(BaseModel):
    total_cards: int
    total_chunks: int
    by_source: dict[str, int]
    by_niche: dict[str, int]
    latest_fetched_at: dict[str, str]
    stale_sources: list[str]


class KBState:
    def __init__(self) -> None:
        self.vector_store = VectorStore()
        self.retriever = HybridRetriever(vector_store=self.vector_store)
        self.initialized = False

    async def warm_index_from_db(self, session: AsyncSession) -> int:
        res = await session.execute(select(ChunkRecord, CardRecord).join(CardRecord, ChunkRecord.card_id == CardRecord.id))
        records: list[dict[str, Any]] = []
        for chunk, card in res.all():
            records.append(
                {
                    "chunk_id": chunk.chunk_id,
                    "card_id": chunk.card_id,
                    "quote": chunk.quote,
                    "source": chunk.source,
                    "niche": chunk.niche,
                    "niche_tags": card.niche_tags,
                    "url": chunk.url,
                    "published_at": chunk.published_at,
                    "retrieved_at": chunk.retrieved_at,
                    "card_name": card.name,
                }
            )
        if records:
            points = self.retriever.index_chunks(records)
            await self.vector_store.upsert_points(points)
        KB_CHUNKS_GAUGE.set(len(self.retriever._chunks))
        return len(records)


state = KBState()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.getenv("KB_AUTO_INIT", "true").lower() in ("1", "true", "yes"):
        try:
            await init_kb_tables()
            factory = get_session_factory()
            async with factory() as session:
                await state.warm_index_from_db(session)
            state.initialized = True
        except (SQLAlchemyError, OSError, RuntimeError, httpx.HTTPError):
            state.initialized = False
    yield


app = FastAPI(title="M6 Knowledge Base (RAG)", version="1.0.0", lifespan=lifespan)


async def upsert_cards_into_kb(
    cards: list[IdeaCard],
    session: AsyncSession,
    run_id: str | None = None,
    source_label: str = "mixed",
) -> UpsertCardsResponse:
    """Deduplicate by URL/id, chunk preserving card_id, persist to DB, and index vectors."""
    rid = run_id or f"ing_{uuid.uuid4().hex[:12]}"
    existing_urls_res = await session.execute(select(CardRecord.url, CardRecord.id))
    existing_urls = {row[0]: row[1] for row in existing_urls_res.all()}

    added = 0
    dropped = 0
    chunk_dicts: list[dict[str, Any]] = []
    seen_batch_urls: set[str] = set()

    for card in cards:
        norm_url = card.url.strip()
        if norm_url in existing_urls or norm_url in seen_batch_urls:
            dropped += 1
            continue
        seen_batch_urls.add(norm_url)
        existing_urls[norm_url] = card.id

        primary_niche = card.niche_tags[0] if card.niche_tags else "general-saas"
        db_card = CardRecord(
            id=card.id,
            name=card.name,
            one_liner=card.summary,
            problem=card.problem,
            customer=card.customer,
            niche=primary_niche,
            niche_tags=list(card.niche_tags),
            stage=card.stage,
            funding_usd=card.funding_usd,
            source=card.source,
            url=norm_url,
            published_at=card.published_at,
            fetched_at=card.fetched_at,
            text=card.text,
        )
        session.add(db_card)
        session.add(
            CardSourceRecord(
                card_id=card.id,
                platform=card.source,
                url=norm_url,
                fetched_at=card.fetched_at,
            )
        )

        chunks = chunk_card_text(card.id, card.text)
        for idx, (chunk_id, quote) in enumerate(chunks):
            session.add(
                ChunkRecord(
                    chunk_id=chunk_id,
                    card_id=card.id,
                    chunk_index=idx,
                    quote=quote,
                    source=card.source,
                    niche=primary_niche,
                    url=norm_url,
                    published_at=card.published_at,
                    retrieved_at=card.fetched_at,
                )
            )
            chunk_dicts.append(
                {
                    "chunk_id": chunk_id,
                    "card_id": card.id,
                    "quote": quote,
                    "source": card.source,
                    "niche": primary_niche,
                    "niche_tags": list(card.niche_tags),
                    "url": norm_url,
                    "published_at": card.published_at,
                    "retrieved_at": card.fetched_at,
                    "card_name": card.name,
                }
            )
        added += 1

    session.add(
        IngestionRunRecord(
            run_id=rid,
            source=source_label,
            added=added,
            dropped=dropped,
            status="completed",
            finished_at=datetime.now(UTC),
        )
    )
    await session.flush()

    if chunk_dicts:
        points = state.retriever.index_chunks(chunk_dicts)
        await state.vector_store.upsert_points(points)
    KB_CARDS_GAUGE.set(len(existing_urls))
    KB_CHUNKS_GAUGE.set(len(state.retriever._chunks))

    return UpsertCardsResponse(
        run_id=rid,
        added=added,
        dropped=dropped,
        chunks_indexed=len(chunk_dicts),
    )


@app.post("/search", response_model=SearchResponse)
async def search_kb(req: SearchRequest) -> SearchResponse:
    """Hybrid search with reranking and filters (matches schemas/README.md)."""
    KB_SEARCH_TOTAL.labels(mode=req.mode).inc()
    with KB_SEARCH_LATENCY.time():
        items, scores = await state.retriever.search(
            query=req.query,
            top_k=req.top_k,
            source=req.filters.source,
            niche=req.filters.niche,
            date_from=req.filters.date_from,
            date_to=req.filters.date_to,
            mode=req.mode,
        )
    return SearchResponse(items=items, scores=scores)


@app.post("/cards/upsert", response_model=UpsertCardsResponse)
async def upsert_cards_endpoint(
    req: UpsertCardsRequest,
    session: Annotated[AsyncSession, Depends(get_kb_session)],
) -> UpsertCardsResponse:
    """Ingest and index IdeaCards without creating URL duplicates."""
    return await upsert_cards_into_kb(
        cards=req.cards,
        session=session,
        run_id=req.run_id,
        source_label=req.source,
    )


@app.get("/coverage", response_model=CoverageResponse)
async def coverage(session: Annotated[AsyncSession, Depends(get_kb_session)]) -> CoverageResponse:
    """Track KB card counts, niche coverage, and source freshness."""
    res = await session.execute(select(CardRecord))
    cards = res.scalars().all()
    by_source: PyCounter[str] = PyCounter()
    by_niche: PyCounter[str] = PyCounter()
    latest: dict[str, date] = {}
    for c in cards:
        by_source[c.source] += 1
        by_niche[c.niche] += 1
        if c.source not in latest or c.fetched_at > latest[c.source]:
            latest[c.source] = c.fetched_at

    stale_cutoff = datetime.now(UTC).date() - timedelta(days=7)
    stale = [src for src, dt in latest.items() if dt < stale_cutoff]

    return CoverageResponse(
        total_cards=len(cards),
        total_chunks=len(state.retriever._chunks),
        by_source=dict(by_source),
        by_niche=dict(by_niche),
        latest_fetched_at={src: dt.isoformat() for src, dt in latest.items()},
        stale_sources=sorted(stale),
    )


@app.get("/cards/{card_id}", response_model=IdeaCard)
async def get_card(
    card_id: str,
    session: Annotated[AsyncSession, Depends(get_kb_session)],
) -> IdeaCard:
    """Return full IdeaCard metadata by ID."""
    res = await session.execute(select(CardRecord).where(CardRecord.id == card_id))
    card = res.scalar_one_or_none()
    if card is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Card not found")
    return IdeaCard(
        id=card.id,
        name=card.name,
        summary=card.one_liner,
        problem=card.problem,
        customer=card.customer,
        niche_tags=list(card.niche_tags),
        stage=card.stage,  # type: ignore[arg-type]
        funding_usd=card.funding_usd,
        source=card.source,
        url=card.url,
        published_at=card.published_at,
        fetched_at=card.fetched_at,
        text=card.text,
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready(
    response: Response,
    session: Annotated[AsyncSession, Depends(get_kb_session)],
) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
        vec_ok = await state.vector_store.ping()
        if not vec_ok:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return {"status": "unavailable"}
    except (SQLAlchemyError, OSError, RuntimeError):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}
    return {"status": "ready"}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
