"""FastAPI application for the deterministic Verdict Engine (M11)."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, field_validator

_PARENTS = Path(__file__).resolve().parents
_REPO_ROOT = _PARENTS[3] if len(_PARENTS) > 3 else _PARENTS[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.dimension_score import DimensionScore
from schemas.profile import StudentProfile
from schemas.verdict import Verdict

try:
    from src.verdict_engine import (
        DIMENSIONS,
        EngineConfig,
        GateInputs,
        apply_whatif,
        compute_verdict,
        default_config_for_goal,
    )
except ImportError:
    from .verdict_engine import (
        DIMENSIONS,
        EngineConfig,
        GateInputs,
        apply_whatif,
        compute_verdict,
        default_config_for_goal,
    )

_VERDICT_LABELS = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE")
_LATENCY_BUCKETS = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0)


class _MetricsStore:
    """Thread-safe in-memory Prometheus metrics for verdict requests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {label: 0 for label in _VERDICT_LABELS}
        self._bucket_counts: list[int] = [0] * (len(_LATENCY_BUCKETS) + 1)
        self._latency_sum: float = 0.0
        self._latency_count: int = 0

    def observe(self, verdict_label: str, elapsed_seconds: float) -> None:
        with self._lock:
            self._counts[verdict_label] = self._counts.get(verdict_label, 0) + 1
            self._latency_sum += elapsed_seconds
            self._latency_count += 1
            for idx, bound in enumerate(_LATENCY_BUCKETS):
                if elapsed_seconds <= bound:
                    self._bucket_counts[idx] += 1
            self._bucket_counts[-1] += 1

    def render_prometheus(self) -> str:
        with self._lock:
            lines = [
                "# HELP verdict_requests_total Total number of verdict evaluations by outcome.",
                "# TYPE verdict_requests_total counter",
            ]
            for label in _VERDICT_LABELS:
                lines.append(
                    f'verdict_requests_total{{verdict="{label}"}} {self._counts[label]}'
                )
            lines.extend(
                [
                    "# HELP verdict_latency_seconds Verdict evaluation latency in seconds.",
                    "# TYPE verdict_latency_seconds histogram",
                ]
            )
            for idx, bound in enumerate(_LATENCY_BUCKETS):
                lines.append(
                    f'verdict_latency_seconds_bucket{{le="{bound}"}} {self._bucket_counts[idx]}'
                )
            lines.append(
                f'verdict_latency_seconds_bucket{{le="+Inf"}} {self._bucket_counts[-1]}'
            )
            lines.append(f"verdict_latency_seconds_sum {self._latency_sum:.6f}")
            lines.append(f"verdict_latency_seconds_count {self._latency_count}")
        return "\n".join(lines) + "\n"


_metrics = _MetricsStore()


def _validate_six_dimensions(scores: list[DimensionScore]) -> list[DimensionScore]:
    seen: set[str] = set()
    duplicates: list[str] = []
    for item in scores:
        if item.dimension in seen:
            duplicates.append(item.dimension)
        seen.add(item.dimension)

    if duplicates:
        raise ValueError(
            f"dimension_scores contains duplicate dimension(s): {sorted(set(duplicates))}"
        )

    expected = set(DIMENSIONS)
    missing = sorted(expected - seen)
    extra = sorted(seen - expected)
    if missing or extra or len(scores) != len(DIMENSIONS):
        raise ValueError(
            f"dimension_scores must contain all 6 dimensions exactly once; "
            f"missing={missing}, extra={extra}"
        )
    return scores


class GateInputsModel(BaseModel):
    """Pydantic request schema for GateInputs."""

    n_independent_sources: int
    n_platforms: int
    estimated_effort_hours: float
    available_hours: float
    has_legal_or_safety_blocker: bool = False
    blocker_name: str | None = None
    has_same_user_clone: bool = False
    clone_product_name: str | None = None
    differentiation_score: float = Field(ge=0.0, le=5.0)

    def to_dataclass(self) -> GateInputs:
        return GateInputs(
            n_independent_sources=self.n_independent_sources,
            n_platforms=self.n_platforms,
            estimated_effort_hours=self.estimated_effort_hours,
            available_hours=self.available_hours,
            has_legal_or_safety_blocker=self.has_legal_or_safety_blocker,
            blocker_name=self.blocker_name,
            has_same_user_clone=self.has_same_user_clone,
            clone_product_name=self.clone_product_name,
            differentiation_score=self.differentiation_score,
        )


class EngineConfigModel(BaseModel):
    """Pydantic request schema for optional EngineConfig override."""

    weights: dict[str, float]
    T_go: float = 70.0
    T_no: float = 50.0
    floor: float = 1.5
    profile_weights_version: str = "w2"
    rubric_version: str = "r5"
    engine_version: str = "m11@v1"

    def to_dataclass(self) -> EngineConfig:
        return EngineConfig(
            weights=dict(self.weights),
            T_go=self.T_go,
            T_no=self.T_no,
            floor=self.floor,
            profile_weights_version=self.profile_weights_version,
            rubric_version=self.rubric_version,
            engine_version=self.engine_version,
        )


class VerdictRequest(BaseModel):
    """Request body for POST /verdict."""

    idea_id: str
    version: int
    run_id: str
    profile: StudentProfile
    dimension_scores: list[DimensionScore]
    gates: GateInputsModel
    config: EngineConfigModel | None = None

    @field_validator("dimension_scores")
    @classmethod
    def check_dimensions(cls, value: list[DimensionScore]) -> list[DimensionScore]:
        return _validate_six_dimensions(value)


class WhatIfRequest(BaseModel):
    """Request body for POST /whatif."""

    verdict: Verdict
    change: dict[str, Any]
    profile: StudentProfile
    new_dimension_scores: list[DimensionScore]
    gates: GateInputsModel
    config: EngineConfigModel | None = None

    @field_validator("new_dimension_scores")
    @classmethod
    def check_dimensions(cls, value: list[DimensionScore]) -> list[DimensionScore]:
        return _validate_six_dimensions(value)


app = FastAPI(title="Verdict Engine Service", version="1.0.0")

# Allow all origins for local development; restrict to explicit origins in production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.post("/verdict", response_model=Verdict)
def create_verdict(req: VerdictRequest) -> Verdict:
    """Compute a deterministic verdict for an evaluated idea."""
    start = time.perf_counter()
    cfg = (
        req.config.to_dataclass()
        if req.config is not None
        else default_config_for_goal(req.profile.goal)
    )
    result = compute_verdict(
        idea_id=req.idea_id,
        version=req.version,
        run_id=req.run_id,
        profile=req.profile,
        dim_scores=req.dimension_scores,
        gates=req.gates.to_dataclass(),
        config=cfg,
    )
    _metrics.observe(result.verdict, time.perf_counter() - start)
    return result


@app.post("/whatif", response_model=Verdict)
def compute_whatif(req: WhatIfRequest) -> Verdict:
    """Apply a what-if dimension change and return the updated verdict."""
    start = time.perf_counter()
    cfg = (
        req.config.to_dataclass()
        if req.config is not None
        else default_config_for_goal(req.profile.goal)
    )
    result = apply_whatif(
        original_verdict=req.verdict,
        change=req.change,
        profile=req.profile,
        new_dim_scores=req.new_dimension_scores,
        gates=req.gates.to_dataclass(),
        config=cfg,
    )
    _metrics.observe(result.verdict, time.perf_counter() - start)
    return result


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    """Readiness probe (pure stateless service, no DB dependency)."""
    return {"status": "ready"}


@app.get("/metrics", response_class=PlainTextResponse)
def metrics() -> PlainTextResponse:
    """Expose Prometheus text-format metrics."""
    return PlainTextResponse(
        content=_metrics.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
