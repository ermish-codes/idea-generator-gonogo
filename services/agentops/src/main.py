"""FastAPI application for M13 AgenticOps (port 8013)."""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import redis
from fastapi import FastAPI, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, generate_latest
from pydantic import BaseModel

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.trace import TraceRecord
from services.agentops.src.budget import BudgetTracker
from services.agentops.src.drift import compute_drift
from services.agentops.src.metrics import increment_step
from services.agentops.src.trace_writer import (
    get_trace_dir,
    list_runs,
    read_trace,
    replay_run,
)

app = FastAPI(title="AgenticOps Service", version="1.0.0")
budget_tracker = BudgetTracker()


class RunIdRequest(BaseModel):
    """Request body containing run_id."""

    run_id: str


class ReplayRequest(BaseModel):
    """Request body for POST /replay."""

    run_id: str
    use_recorded_responses: bool = True


class BudgetRecordRequest(BaseModel):
    """Request body for POST /budget/record."""

    run_id: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    pages: int = 0


@app.post("/trace")
def post_trace(record: TraceRecord) -> dict[str, bool]:
    """Append a TraceRecord to JSONL and update Prometheus step/token/cost metrics."""
    increment_step(record, write_to_trace=True)
    return {"ok": True}


@app.get("/runs/{run_id}/trace", response_model=list[TraceRecord])
def get_run_trace(run_id: str) -> list[TraceRecord]:
    """Return all recorded TraceRecords for run_id."""
    return read_trace(run_id)


@app.get("/runs")
def get_runs() -> list[dict[str, Any]]:
    """List runs from trace directory with summary cost, latency, and status."""
    trace_dir = get_trace_dir()
    items: list[dict[str, Any]] = []
    for run_id in list_runs():
        records = read_trace(run_id)
        path = trace_dir / f"{run_id}.jsonl"
        created_at = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat()
        has_error = any(r.error for r in records)
        has_decision = any(r.kind == "decision" for r in records)
        run_status = "failed" if has_error else ("done" if has_decision else "running")
        items.append(
            {
                "run_id": run_id,
                "cost": round(sum(r.cost_usd for r in records), 6),
                "latency_ms": sum(r.latency_ms for r in records),
                "status": run_status,
                "created_at": created_at,
            }
        )
    return items


@app.post("/replay")
def post_replay(req: ReplayRequest) -> dict[str, Any]:
    """Replay/summarize a recorded run from its JSONL trace."""
    _ = req.use_recorded_responses
    return replay_run(req.run_id)


@app.post("/budget/start")
def post_budget_start(req: RunIdRequest) -> dict[str, Any]:
    """Initialize budget tracking for a run."""
    budget_tracker.start_run(req.run_id)
    return {"ok": True, "run_id": req.run_id}


@app.post("/budget/check")
def post_budget_check(req: RunIdRequest) -> dict[str, Any]:
    """Check current budget status for a run."""
    return budget_tracker.check(req.run_id)


@app.post("/budget/record")
def post_budget_record(req: BudgetRecordRequest) -> dict[str, Any]:
    """Record step resource usage in the budget tracker."""
    budget_tracker.record_step(
        req.run_id,
        tokens_in=req.tokens_in,
        tokens_out=req.tokens_out,
        cost_usd=req.cost_usd,
        pages=req.pages,
    )
    return budget_tracker.summary(req.run_id)


@app.get("/budget/{run_id}/summary")
def get_budget_summary(run_id: str) -> dict[str, Any]:
    """Return full budget usage summary for run_id."""
    return budget_tracker.summary(run_id)


@app.get("/drift-report")
def get_drift_report(window_days: int = 7) -> dict[str, Any]:
    """Compute drift report over the trailing window_days."""
    return compute_drift(window_days=window_days)


def _metric_sample_sum(metric_name: str) -> float:
    total = 0.0
    for metric in REGISTRY.collect():
        if metric.name == metric_name:
            for sample in metric.samples:
                if sample.name == f"{metric_name}_total" or sample.name == metric_name:
                    total += float(sample.value)
    return total


@app.get("/dashboard")
def get_dashboard() -> dict[str, Any]:
    """Aggregate operational metrics and verdict distribution for the UI."""
    drift = compute_drift(window_days=7)
    dist: dict[str, int] = drift["verdict_distribution"]
    total_verdicts = sum(dist.values())

    agent_latencies: dict[str, list[int]] = {}
    total_cost = 0.0
    for run_id in list_runs():
        for rec in read_trace(run_id):
            total_cost += rec.cost_usd
            agent_latencies.setdefault(rec.agent, []).append(rec.latency_ms)

    latency_per_agent = {
        agent: round(sum(vals) / len(vals), 2)
        for agent, vals in agent_latencies.items()
        if vals
    }
    cost_per_verdict = (
        round(total_cost / total_verdicts, 4) if total_verdicts > 0 else 0.0
    )

    hits = _metric_sample_sum("agentops_cache_hits")
    misses = _metric_sample_sum("agentops_cache_misses")
    cache_hit_rate = round(hits / (hits + misses), 4) if (hits + misses) > 0 else 0.0

    return {
        "cost_per_verdict": cost_per_verdict,
        "latency_per_agent": latency_per_agent,
        "cache_hit_rate": cache_hit_rate,
        "fallbacks": int(_metric_sample_sum("agentops_fallbacks")),
        "approvals": {
            "requested": int(_metric_sample_sum("agentops_approvals_requested")),
            "granted": int(_metric_sample_sum("agentops_approvals_granted")),
            "denied": int(_metric_sample_sum("agentops_approvals_denied")),
        },
        "blocked_injections": int(_metric_sample_sum("agentops_injections_blocked")),
        "verdict_distribution": dist,
    }


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/ready")
def ready(response: Response) -> dict[str, str]:
    """Readiness probe verifying trace dir is writable and optional Redis is up."""
    try:
        trace_dir = get_trace_dir()
        probe_file = trace_dir / ".ready_probe"
        probe_file.write_text("ok", encoding="utf-8")
        probe_file.unlink(missing_ok=True)

        redis_url = os.getenv("REDIS_URL", "").strip()
        if redis_url:
            r = redis.from_url(redis_url, socket_connect_timeout=2)
            r.ping()
    except (OSError, redis.RedisError):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}
    return {"status": "ready"}


@app.get("/metrics")
def metrics() -> Response:
    """Expose Prometheus text-format metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
