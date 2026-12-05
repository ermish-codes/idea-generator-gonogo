"""FastAPI service and CronJob CLI for M4 Scout agents."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import structlog
from fastapi import FastAPI, HTTPException, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.idea_card import IdeaCard
from services.scouts.src.client import M5FetchClient
from services.scouts.src.connectors import CONNECTORS

logger = structlog.get_logger("m4-scouts-app")

SCOUT_RUNS_TOTAL = Counter(
    "scouts_runs_total",
    "Total scout runs by source and status",
    ["source", "status"],
)
SCOUT_CARDS_TOTAL = Counter(
    "scouts_cards_collected_total",
    "Total IdeaCards collected by scouts",
    ["source"],
)
SCOUT_ERRORS_TOTAL = Counter(
    "scouts_errors_total",
    "Total per-source/item errors encountered during scouting",
    ["source"],
)
SCOUT_LATENCY_SECONDS = Histogram(
    "scouts_run_latency_seconds",
    "Duration of scout runs in seconds",
    ["source"],
)


class ScoutRequest(BaseModel):
    """On-demand scout trigger payload."""

    source: str = Field(default="all")
    query: str | None = None
    limit: int = Field(default=20, ge=1, le=200)


class ScoutResponse(BaseModel):
    """Collected IdeaCards, telemetry, and non-fatal source errors."""

    cards: list[IdeaCard]
    fetched: int
    sources: list[str] = Field(default_factory=list)
    collected_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    duration_ms: float = 0.0
    errors: list[str] = Field(default_factory=list)


class ScoutsState:
    """Mutable runtime state for tests and dependency injection."""

    def __init__(self) -> None:
        self.fetcher: M5FetchClient | None = None

    def get_fetcher(self) -> M5FetchClient:
        if self.fetcher is None:
            self.fetcher = M5FetchClient()
        return self.fetcher


state = ScoutsState()
app = FastAPI(title="M4 Scout Agents", version="1.0.0")


async def run_scout(
    source: str,
    query: str | None = None,
    limit: int = 20,
    fetcher: M5FetchClient | None = None,
) -> ScoutResponse:
    """Execute one or all scout connectors via M5 Tool Layer."""
    client = fetcher or state.get_fetcher()
    sources = ["hackernews", "github", "reddit"] if source == "all" else [source.lower()]

    all_cards: list[IdeaCard] = []
    all_errors: list[str] = []
    per_source_limit = max(1, limit // len(sources)) if source == "all" else limit
    t0 = time.perf_counter()

    for src in sources:
        fn = CONNECTORS.get(src)
        if fn is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported scout source '{src}'. Valid: {sorted(CONNECTORS)}",
            )
        with SCOUT_LATENCY_SECONDS.labels(source=src).time():
            cards, errors = await fn(client, query=query, limit=per_source_limit)
        SCOUT_CARDS_TOTAL.labels(source=src).inc(len(cards))
        if errors:
            SCOUT_ERRORS_TOTAL.labels(source=src).inc(len(errors))
            SCOUT_RUNS_TOTAL.labels(source=src, status="partial" if cards else "error").inc()
        else:
            SCOUT_RUNS_TOTAL.labels(source=src, status="ok").inc()
        all_cards.extend(cards)
        all_errors.extend(errors)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return ScoutResponse(
        cards=all_cards,
        fetched=len(all_cards),
        sources=sources,
        collected_at=datetime.now(UTC).isoformat(),
        duration_ms=elapsed_ms,
        errors=all_errors,
    )


@app.post("/scout", response_model=ScoutResponse)
async def scout_endpoint(req: ScoutRequest) -> ScoutResponse:
    """Trigger on-demand scouting for a source (or 'all') through M5."""
    return await run_scout(source=req.source, query=req.query, limit=req.limit)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    """Readiness probe."""
    return {"status": "ready"}


@app.get("/metrics")
async def metrics() -> Response:
    """Prometheus metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Kubernetes CronJobs (e.g., --source hn --limit 50)."""
    parser = argparse.ArgumentParser(description="M4 Scout agent CLI")
    parser.add_argument("--source", default="all", help="hackernews|hn|github|reddit|all")
    parser.add_argument("--query", default=None, help="Optional search query")
    parser.add_argument("--limit", type=int, default=30, help="Max cards to fetch")
    parser.add_argument("--out", default=None, help="Optional JSONL output file")
    args = parser.parse_args(argv)

    result = asyncio.run(run_scout(source=args.source, query=args.query, limit=args.limit))
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8") as fh:
            for card in result.cards:
                fh.write(card.model_dump_json() + "\n")
    else:
        print(
            json.dumps(
                {
                    "sources": result.sources,
                    "collected_at": result.collected_at,
                    "duration_ms": result.duration_ms,
                    "fetched": result.fetched,
                    "errors": result.errors,
                }
            )
        )
    return 0 if (result.fetched > 0 or not result.errors) else 1


if __name__ == "__main__":
    raise SystemExit(main())
