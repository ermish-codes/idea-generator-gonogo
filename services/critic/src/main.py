"""FastAPI application for M12 Critic and Guardrails (port 8012)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field, model_validator

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.evidence import EvidenceItem
from services._shared.metrics import safe_counter
from services.critic.src.approval_gate import Action, needs_approval
from services.critic.src.claim_checker import ClaimVerdict, check_claim
from services.critic.src.injection_filter import sanitize, sanitize_evidence_items
from services.critic.src.input_rail import validate_profile_inputs, validate_user_input

CLAIMS_CHECKED_TOTAL = safe_counter(
    "claims_checked_total",
    "Total claims checked by verdict outcome",
    ["verdict"],
)
INJECTIONS_BLOCKED_TOTAL = safe_counter(
    "injections_blocked_total",
    "Total inputs flagged by the prompt-injection filter",
)
RAIL_REJECTIONS_TOTAL = safe_counter(
    "rail_rejections_total",
    "Total input rail rejections by flag",
    ["flag"],
)
APPROVALS_REQUESTED_TOTAL = safe_counter(
    "approvals_requested_total",
    "Total actions requiring human approval",
)
HARD_REJECTS_TOTAL = safe_counter(
    "hard_rejects_total",
    "Total actions hard-rejected for exceeding 120% budget cap",
)


class ClaimInput(BaseModel):
    """Single claim with cited evidence_ids."""

    text: str
    evidence_ids: list[str]


class CheckRequest(BaseModel):
    """Request body for POST /check."""

    claims: list[ClaimInput]
    evidence_pool: list[EvidenceItem]


class SanitizeRequest(BaseModel):
    """Request body for POST /sanitize (either text or evidence_items)."""

    text: str | None = None
    evidence_items: list[EvidenceItem] | None = None

    @model_validator(mode="after")
    def validate_one_of(self) -> SanitizeRequest:
        if self.text is None and self.evidence_items is None:
            raise ValueError("Provide either 'text' or 'evidence_items'")
        if self.text is not None and self.evidence_items is not None:
            raise ValueError("Provide only one of 'text' or 'evidence_items'")
        return self


class RailRequest(BaseModel):
    """Request body for POST /rail (either text+kind or profile dict)."""

    text: str | None = None
    kind: Literal["idea", "query", "answer"] = "idea"
    profile: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_one_of(self) -> RailRequest:
        if self.text is None and self.profile is None:
            raise ValueError("Provide either 'text' or 'profile'")
        if self.text is not None and self.profile is not None:
            raise ValueError("Provide only one of 'text' or 'profile'")
        return self


class ApproveCheckRequest(BaseModel):
    """Request body for POST /approve-check."""

    action: Action
    run_budget_remaining_usd: float = Field(ge=0.0)
    run_spent_usd: float = Field(ge=0.0)


app = FastAPI(title="Critic & Guardrails Service", version="1.0.0")


@app.post("/check")
def check_claims(req: CheckRequest) -> dict[str, Any]:
    """Verify each claim against the evidence pool."""
    results: list[dict[str, Any]] = []
    unknown_citations: list[str] = []

    for claim in req.claims:
        res = check_claim(claim.text, claim.evidence_ids, req.evidence_pool)
        results.append(res)
        CLAIMS_CHECKED_TOTAL.labels(verdict=res["verdict"]).inc()
        for uid in res["unknown_ids"]:
            if uid not in unknown_citations:
                unknown_citations.append(uid)

    overall_supported = bool(results) and all(
        r["verdict"] == ClaimVerdict.SUPPORTED.value for r in results
    )
    return {
        "results": results,
        "overall_supported": overall_supported,
        "unknown_citations": unknown_citations,
    }


@app.post("/sanitize")
def sanitize_input(req: SanitizeRequest) -> dict[str, Any]:
    """Sanitize raw text or a list of EvidenceItems."""
    if req.text is not None:
        res = sanitize(req.text)
        if res["flagged"]:
            INJECTIONS_BLOCKED_TOTAL.inc()
        return res

    items = req.evidence_items or []
    all_matches: list[dict[str, Any]] = []
    flagged = False
    for idx, item in enumerate(items):
        res = sanitize(item.quote)
        if res["flagged"]:
            flagged = True
            INJECTIONS_BLOCKED_TOTAL.inc()
            for m in res["matches"]:
                all_matches.append({"item_index": idx, **m})

    clean_items = [item.model_dump(mode="json") for item in sanitize_evidence_items(items)]
    return {
        "clean_items": clean_items,
        "flagged": flagged,
        "matches": all_matches,
    }


@app.post("/rail")
def rail_check(req: RailRequest) -> dict[str, Any]:
    """Validate user text or profile inputs."""
    res = (
        validate_user_input(req.text, kind=req.kind)
        if req.text is not None
        else validate_profile_inputs(req.profile or {})
    )
    if not res["ok"]:
        for flag in res["flags"]:
            RAIL_REJECTIONS_TOTAL.labels(flag=flag).inc()
    return res


@app.post("/approve-check")
def approve_check(req: ApproveCheckRequest) -> dict[str, Any]:
    """Evaluate whether an expensive action needs human approval or hits hard cap."""
    res = needs_approval(
        req.action,
        run_budget_remaining_usd=req.run_budget_remaining_usd,
        run_spent_usd=req.run_spent_usd,
    )
    if res.get("needs_approval"):
        APPROVALS_REQUESTED_TOTAL.inc()
    if res.get("hard_reject"):
        HARD_REJECTS_TOTAL.inc()
    return res


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    """Readiness probe (deterministic stateless service)."""
    return {"status": "ready"}


@app.get("/metrics")
def metrics() -> Response:
    """Expose Prometheus text-format metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
