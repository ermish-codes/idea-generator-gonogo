"""FastAPI service for M7 Niche and Trend Analyst."""

from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.idea_card import IdeaCard
from schemas.niche import Niche, NicheGap, NicheStats
from services.analyst.src.analyzer import analyze_cards
from services.kb.src.db import (
    CardRecord,
    NicheRecord,
    NicheStatsRecord,
    get_kb_session,
    init_kb_tables,
)

ANALYST_RUNS_TOTAL = Counter("analyst_runs_total", "Total M7 /analyze executions")
ANALYST_NICHES_GAUGE = Gauge("analyst_niches_total", "Current number of tracked niches")
ANALYST_GAPS_GAUGE = Gauge("analyst_gaps_total", "Current number of extracted gaps")


class AnalyzeRequest(BaseModel):
    cards: list[IdeaCard] | None = None
    min_cluster_size: int = Field(default=2, ge=1, le=50)


class AnalyzeResponse(BaseModel):
    niches: list[Niche]
    stats: list[NicheStats]
    gaps: list[NicheGap]


class AnalystState:
    def __init__(self) -> None:
        self.gaps_cache: list[NicheGap] = []


state = AnalystState()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.getenv("ANALYST_AUTO_INIT", "true").lower() in ("1", "true", "yes"):
        with suppress(SQLAlchemyError, OSError, RuntimeError):
            await init_kb_tables()
    yield


app = FastAPI(title="M7 Niche and Trend Analyst", version="1.0.0", lifespan=lifespan)


def _db_cards_to_schemas(rows: list[CardRecord]) -> list[IdeaCard]:
    return [
        IdeaCard(
            id=r.id,
            name=r.name,
            summary=r.one_liner,
            problem=r.problem,
            customer=r.customer,
            niche_tags=list(r.niche_tags),
            stage=r.stage,  # type: ignore[arg-type]
            funding_usd=r.funding_usd,
            source=r.source,
            url=r.url,
            published_at=r.published_at,
            fetched_at=r.fetched_at,
            text=r.text,
        )
        for r in rows
    ]


@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze_endpoint(
    req: AnalyzeRequest,
    session: Annotated[AsyncSession, Depends(get_kb_session)],
) -> AnalyzeResponse:
    """Cluster cards into named niches, persist niches/niche_stats, and compute gap list."""
    ANALYST_RUNS_TOTAL.inc()
    if req.cards is not None:
        cards = req.cards
    else:
        res = await session.execute(select(CardRecord))
        cards = _db_cards_to_schemas(list(res.scalars().all()))

    output = analyze_cards(cards, min_cluster_size=req.min_cluster_size)

    # Refresh persisted niches & niche_stats tables cleanly
    await session.execute(delete(NicheStatsRecord))
    await session.execute(delete(NicheRecord))
    await session.flush()

    for n in output.niches:
        session.add(
            NicheRecord(
                id=n.id,
                name=n.name,
                description=n.description,
                size=n.size,
                trend_slope=n.trend_slope,
                trend_label=n.trend_label,
                top_tags=list(n.top_tags),
            )
        )
    await session.flush()

    for st in output.stats:
        session.add(
            NicheStatsRecord(
                niche_id=st.niche_id,
                month=st.month,
                launches=st.launches,
                mentions=st.mentions,
            )
        )
    await session.flush()

    state.gaps_cache = output.gaps
    ANALYST_NICHES_GAUGE.set(len(output.niches))
    ANALYST_GAPS_GAUGE.set(len(output.gaps))
    return AnalyzeResponse(niches=output.niches, stats=output.stats, gaps=output.gaps)


@app.get("/niches", response_model=list[Niche])
async def list_niches(
    session: Annotated[AsyncSession, Depends(get_kb_session)],
) -> list[Niche]:
    """List persisted niches ordered by size."""
    res = await session.execute(select(NicheRecord).order_by(NicheRecord.size.desc()))
    rows = res.scalars().all()
    return [
        Niche(
            id=r.id,
            name=r.name,
            description=r.description,
            size=r.size,
            trend_slope=r.trend_slope,
            trend_label=r.trend_label,  # type: ignore[arg-type]
            top_tags=list(r.top_tags),
            updated_at=r.updated_at,
        )
        for r in rows
    ]


@app.get("/niches/{niche_id}/stats", response_model=list[NicheStats])
async def niche_stats(
    niche_id: str,
    session: Annotated[AsyncSession, Depends(get_kb_session)],
) -> list[NicheStats]:
    """Return monthly time series for a niche."""
    res = await session.execute(
        select(NicheStatsRecord)
        .where(NicheStatsRecord.niche_id == niche_id)
        .order_by(NicheStatsRecord.month.asc())
    )
    return [
        NicheStats(
            niche_id=r.niche_id,
            month=r.month,
            launches=r.launches,
            mentions=r.mentions,
        )
        for r in res.scalars().all()
    ]


@app.get("/gaps", response_model=list[NicheGap])
async def list_gaps(
    session: Annotated[AsyncSession, Depends(get_kb_session)],
) -> list[NicheGap]:
    """Return market gaps feeding M8 (Ideation) and M9 (Validators)."""
    if not state.gaps_cache:
        res = await session.execute(select(CardRecord))
        cards = _db_cards_to_schemas(list(res.scalars().all()))
        if cards:
            state.gaps_cache = analyze_cards(cards).gaps
    return state.gaps_cache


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
    except (SQLAlchemyError, OSError, RuntimeError):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}
    return {"status": "ready"}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
