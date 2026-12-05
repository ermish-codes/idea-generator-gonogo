"""FastAPI application for the M9 Validation Agents (4 parallel scorers)."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.dimension_score import DimensionScore
from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile
from services._shared.metrics import safe_counter, safe_histogram
from services.validators.src.llm_adapter import LLMClient, get_client
from services.validators.src.orchestrator import run_all_scorers_detailed

SCORER_REQUESTS_TOTAL = safe_counter(
    "scorer_requests_total",
    "Total scorer evaluations by dimension and outcome",
    ["dimension", "outcome"],
)
SCORER_LATENCY_SECONDS = safe_histogram(
    "scorer_latency_seconds",
    "End-to-end /score latency in seconds",
)
SCORER_FALLBACK_TOTAL = safe_counter(
    "scorer_fallback_total",
    "Total fallback LLM invocations",
)


class ScoreRequest(BaseModel):
    """Request body for POST /score."""

    idea_text: str
    profile: StudentProfile
    evidence: list[EvidenceItem]


class AbstainItem(BaseModel):
    """Abstained dimension and reason."""

    dimension: str
    reason: str


class ScoreResponse(BaseModel):
    """Response body for POST /score."""

    scores: list[DimensionScore]
    abstains: list[AbstainItem]
    complete: bool
    elapsed_ms: int


app = FastAPI(title="Validation Agents Service", version="1.0.0")


def get_llm_client() -> LLMClient:
    """Factory hook for LLMClient (overridable in tests)."""
    return get_client()


@app.post("/score", response_model=ScoreResponse)
async def score_idea(req: ScoreRequest) -> ScoreResponse:
    """Run all 4 parallel scorers across the 6 rubric dimensions."""
    start = time.perf_counter()
    llm = get_llm_client()
    scores, abstains = await run_all_scorers_detailed(
        idea_text=req.idea_text,
        profile=req.profile,
        evidence=req.evidence,
        llm=llm,
    )
    elapsed_sec = time.perf_counter() - start
    if getattr(SCORER_LATENCY_SECONDS, "_labelnames", ()):
        SCORER_LATENCY_SECONDS.labels(dimension="all").observe(elapsed_sec)
    else:
        SCORER_LATENCY_SECONDS.observe(elapsed_sec)

    for s in scores:
        SCORER_REQUESTS_TOTAL.labels(dimension=s.dimension, outcome="success").inc()
    for a in abstains:
        SCORER_REQUESTS_TOTAL.labels(dimension=a["dimension"], outcome="abstain").inc()

    return ScoreResponse(
        scores=scores,
        abstains=[
            AbstainItem(
                dimension=a["dimension"],
                reason=a["reason"] or "abstained",
            )
            for a in abstains
        ],
        complete=(len(scores) == 6 and len(abstains) == 0),
        elapsed_ms=int(elapsed_sec * 1000),
    )


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/ready")
async def ready(response: Response) -> dict[str, str]:
    """Readiness probe verifying Ollama /api/tags is reachable."""
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{base_url}/api/tags")
            resp.raise_for_status()
    except (httpx.HTTPError, OSError):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}
    return {"status": "ready"}


@app.get("/metrics")
async def metrics() -> Response:
    """Expose Prometheus text-format metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
