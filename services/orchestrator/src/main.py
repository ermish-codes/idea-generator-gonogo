"""FastAPI application for M3 Orchestrator (port 8003)."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any, Literal

import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    generate_latest,
)
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sse_starlette.sse import EventSourceResponse

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile
from schemas.verdict import Verdict
from services._shared.metrics import safe_counter, safe_gauge, safe_histogram
from services.orchestrator.src.clients import ServiceClients
from services.orchestrator.src.events import EventBus
from services.orchestrator.src.runner import RunManager
from services.orchestrator.src.state_machine import RunState, WorkflowKind

ORCHESTRATOR_RUNS_TOTAL = safe_counter(
    "orchestrator_runs_total",
    "Total orchestrator runs by workflow and state",
    ["workflow", "state"],
)
ORCHESTRATOR_STEP_LATENCY_SECONDS = safe_histogram(
    "orchestrator_step_latency_seconds",
    "Step execution latency in seconds",
    ["step"],
)
ORCHESTRATOR_ACTIVE_RUNS = safe_gauge(
    "orchestrator_active_runs",
    "Currently active orchestrator runs",
)


def _create_default_clients() -> ServiceClients:
    return ServiceClients(
        kb_url=os.getenv("KB_SERVICE_URL", "http://localhost:8006"),
        scorer_url=os.getenv("SCORER_SERVICE_URL", "http://localhost:8009"),
        verdict_url=os.getenv("VERDICT_SERVICE_URL", "http://localhost:8011"),
        critic_url=os.getenv("CRITIC_SERVICE_URL", "http://localhost:8012"),
        agentops_url=os.getenv("AGENTOPS_SERVICE_URL", "http://localhost:8013"),
    )


def _get_db_factory() -> Any:
    try:
        from services.gateway.src.db.session import async_session_maker

        return async_session_maker
    except (ImportError, OSError, RuntimeError):
        return None


bus = EventBus(redis_url=os.getenv("REDIS_URL"))
clients = _create_default_clients()
manager = RunManager(
    clients=clients,
    bus=bus,
    db_session_factory=_get_db_factory(),
    redis_url=os.getenv("REDIS_URL"),
)

app = FastAPI(title="Orchestrator Service", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ValidateRequest(BaseModel):
    """Request body for POST /validate."""

    idea_text: str
    profile: StudentProfile


class DiscoverRequest(BaseModel):
    """Request body for POST /discover."""

    niche: str | None = None
    profile: StudentProfile


class ApproveRequest(BaseModel):
    """Request body for POST /runs/{run_id}/approve."""

    action: str
    decision: Literal["approved", "declined"]


class AnswerRequest(BaseModel):
    """Request body for POST /runs/{run_id}/answer."""

    question_id: str
    answer: str


class ChallengeRequest(BaseModel):
    """Request body for POST /ideas/{idea_id}/challenge."""

    claim_text: str
    evidence_ids: list[str]
    evidence_pool: list[EvidenceItem]


class WhatIfRequest(BaseModel):
    """Request body for POST /ideas/{idea_id}/whatif."""

    original_verdict: Verdict
    change: dict[str, Any]
    profile: StudentProfile
    new_dimension_scores: list[dict[str, Any]] | None = None
    gates: dict[str, Any] | None = None


@app.post("/validate", status_code=status.HTTP_202_ACCEPTED)
async def start_validate(req: ValidateRequest) -> dict[str, str]:
    """Start an asynchronous Validate workflow run."""
    run_id = await manager.start_run(
        WorkflowKind.VALIDATE,
        profile=req.profile,
        idea_text=req.idea_text,
    )
    ORCHESTRATOR_RUNS_TOTAL.labels(workflow="validate", state="started").inc()
    return {"run_id": run_id}


@app.post("/discover", status_code=status.HTTP_202_ACCEPTED)
async def start_discover(req: DiscoverRequest) -> dict[str, str]:
    """Start an asynchronous Discover workflow run."""
    run_id = await manager.start_run(
        WorkflowKind.DISCOVER,
        profile=req.profile,
        niche=req.niche,
    )
    ORCHESTRATOR_RUNS_TOTAL.labels(workflow="discover", state="started").inc()
    return {"run_id": run_id}


@app.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict[str, Any]:
    """Return current state and results of a run."""
    ctx = await manager.get(run_id)
    if ctx is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return {
        "run_id": ctx.run_id,
        "workflow": ctx.workflow.value,
        "state": ctx.state.value,
        "current_step": ctx.current_step.value if ctx.current_step else None,
        "steps_completed": list(ctx.steps_completed),
        "spent_usd": ctx.spent_usd,
        "tokens_in": ctx.tokens_in,
        "tokens_out": ctx.tokens_out,
        "result": ctx.result if ctx.state == RunState.COMPLETED else None,
        "error": ctx.error if ctx.state == RunState.FAILED else None,
        "created_at": ctx.created_at,
    }


@app.get("/runs/{run_id}/events")
async def stream_run_events(run_id: str) -> EventSourceResponse:
    """Stream run events via Server-Sent Events (SSE)."""
    ctx = await manager.get(run_id)
    if ctx is None:
        raise HTTPException(status_code=404, detail="Run not found")

    async def event_generator() -> AsyncGenerator[dict[str, str], None]:
        q = await manager.bus.subscribe(run_id)
        try:
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield {
                        "event": str(event.get("type", "message")),
                        "data": json.dumps(event),
                    }
                    if event.get("type") in ("run_completed", "error"):
                        break
                except TimeoutError:
                    yield {"event": "ping", "data": ""}
                    cur = await manager.get(run_id)
                    if cur and cur.state in (
                        RunState.COMPLETED,
                        RunState.FAILED,
                        RunState.CANCELLED,
                    ) and q.empty():
                        break
        finally:
            await manager.bus.unsubscribe(run_id, q)

    return EventSourceResponse(event_generator())


@app.post("/runs/{run_id}/approve")
async def approve_run(run_id: str, req: ApproveRequest) -> dict[str, bool]:
    """Resolve a pending human approval for run_id."""
    ok = await manager.approve(run_id, req.action, req.decision)
    return {"ok": ok}


@app.post("/runs/{run_id}/answer")
async def answer_run(run_id: str, req: AnswerRequest) -> dict[str, bool]:
    """Provide a user answer for a waiting run."""
    ok = await manager.answer(run_id, req.question_id, req.answer)
    return {"ok": ok}


@app.post("/ideas/{idea_id}/challenge")
async def challenge_idea(idea_id: str, req: ChallengeRequest) -> dict[str, Any]:
    """Proxy claim verification to M12 /check."""
    _ = idea_id
    return await manager.clients.check_claims(
        claims=[{"text": req.claim_text, "evidence_ids": req.evidence_ids}],
        evidence_pool=[e.model_dump(mode="json") for e in req.evidence_pool],
    )


@app.post("/ideas/{idea_id}/whatif")
async def whatif_idea(idea_id: str, req: WhatIfRequest) -> dict[str, Any]:
    """Proxy what-if simulation to M11 /whatif."""
    _ = idea_id
    orig = req.original_verdict
    dim_scores = req.new_dimension_scores or [
        s.model_dump(mode="json") for s in orig.scores
    ]
    gates = req.gates or {
        "n_independent_sources": 4,
        "n_platforms": 2,
        "estimated_effort_hours": 80.0,
        "available_hours": float(
            req.profile.hours_per_week
            * req.profile.weeks_available
            * req.profile.team_size
        ),
        "has_legal_or_safety_blocker": orig.gates.risk == "fail",
        "blocker_name": None,
        "has_same_user_clone": orig.gates.duplicate == "fail",
        "clone_product_name": None,
        "differentiation_score": 3.0,
    }
    return await manager.clients.whatif(
        {
            "verdict": orig.model_dump(mode="json"),
            "change": req.change,
            "profile": req.profile.model_dump(mode="json"),
            "new_dimension_scores": dim_scores,
            "gates": gates,
        }
    )


@app.get("/runs")
async def list_all_runs() -> dict[str, list[dict[str, Any]]]:
    """List recent runs from RunManager memory."""
    runs_out = [
        {
            "run_id": ctx.run_id,
            "workflow": ctx.workflow.value,
            "state": ctx.state.value,
            "created_at": ctx.created_at,
            "spent_usd": ctx.spent_usd,
        }
        for ctx in manager.runs.values()
    ]
    return {"runs": runs_out}


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/ready")
async def ready(response: Response) -> dict[str, Any]:
    """Readiness probe checking Redis, Postgres, and M13 AgenticOps."""
    checks: dict[str, bool] = {"redis": False, "postgres": False, "agentops": False}
    try:
        redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        r = aioredis.from_url(redis_url, socket_connect_timeout=2)
        await r.ping()
        await r.aclose()
        checks["redis"] = True
    except (RedisError, OSError, TimeoutError):
        checks["redis"] = False

    try:
        if manager.db_factory is not None:
            async with manager.db_factory() as session:
                await session.execute(text("SELECT 1"))
            checks["postgres"] = True
    except (SQLAlchemyError, OSError, RuntimeError):
        checks["postgres"] = False

    try:
        async with httpx.AsyncClient(timeout=2.0) as hc:
            resp = await hc.get(f"{manager.clients.agentops_url}/health")
            resp.raise_for_status()
        checks["agentops"] = True
    except (httpx.HTTPError, OSError):
        checks["agentops"] = False

    if not all(checks.values()):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "checks": checks}
    return {"status": "ready", "checks": checks}


@app.get("/metrics")
async def metrics() -> Response:
    """Expose Prometheus text-format metrics."""
    active = sum(
        1
        for ctx in manager.runs.values()
        if ctx.state in (RunState.RUNNING, RunState.WAITING_APPROVAL, RunState.WAITING_ANSWER)
    )
    ORCHESTRATOR_ACTIVE_RUNS.set(active)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
