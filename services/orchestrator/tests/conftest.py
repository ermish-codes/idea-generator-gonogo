"""Shared fixtures and FakeServiceClients for M3 Orchestrator tests."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.profile import StudentProfile


class FakeServiceClients:
    """In-memory fake implementing ServiceClients interface without network."""

    def __init__(self) -> None:
        self.agentops_url: str = "http://127.0.0.1:59999"
        self.calls: list[tuple[str, Any]] = []
        self.traces: list[dict[str, Any]] = []
        self.rail_ok: bool = True
        self.rail_reason: str | None = None
        self.budget_ok: bool = True
        self.search_items: list[dict[str, Any]] = [
            {
                "evidence_id": f"card_{i}#c0",
                "card_id": f"card_{i}",
                "quote": "Manual grading and slow export frustrate TAs.",
                "source": "hackernews" if i % 2 == 0 else "github",
                "url": f"https://example.com/{i}",
                "retrieved_at": "2026-12-04",
            }
            for i in range(4)
        ]
        self.score_complete: bool = True
        self.score_value: float = 4.0
        self.verdict_label: str = "GO"
        self.verdict_score: float = 78.0
        self.verdict_stability: str = "STABLE"
        self.claim_verdict: str = "SUPPORTED"
        self.approve_needs: bool = False
        self.approve_hard_reject: bool = False

    async def rail(self, text: str, kind: str = "idea") -> dict[str, Any]:
        self.calls.append(("rail", {"text": text, "kind": kind}))
        return {"ok": self.rail_ok, "reason": self.rail_reason, "sanitized": text, "flags": []}

    async def rail_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("rail_profile", profile))
        return {"ok": True, "reason": None, "sanitized": profile, "flags": []}

    async def search(
        self, query: str, top_k: int = 10, filters: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self.calls.append(("search", {"query": query, "top_k": top_k, "filters": filters}))
        return {
            "items": self.search_items[:top_k],
            "scores": [1.0] * min(len(self.search_items), top_k),
        }

    async def score(
        self, idea_text: str, profile: dict[str, Any], evidence: list[dict[str, Any]]
    ) -> dict[str, Any]:
        self.calls.append(("score", {"idea_text": idea_text, "n_evidence": len(evidence)}))
        dims = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
        if not self.score_complete:
            dims = dims[:4]
        scores = [
            {
                "dimension": d,
                "score": self.score_value,
                "confidence": 0.85,
                "evidence_ids": [evidence[0]["evidence_id"]] if evidence else ["abstain"],
                "features": {},
                "reason": f"Scored {d}",
                "rubric_version": f"{d}@v3",
                "model": "fake-llama",
            }
            for d in dims
        ]
        return {"scores": scores, "abstains": [], "complete": self.score_complete, "elapsed_ms": 12}

    async def verdict(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("verdict", payload))
        return {
            "idea_id": payload["idea_id"],
            "version": payload.get("version", 1),
            "run_id": payload["run_id"],
            "verdict": self.verdict_label,
            "stability": self.verdict_stability,
            "score": self.verdict_score,
            "confidence": 0.85,
            "gates": {
                "evidence": "pass" if len(self.search_items) >= 3 else "fail",
                "feasibility": "pass",
                "risk": "pass",
                "duplicate": "pass",
            },
            "weights": {"demand_pain": 15, "competition": 15, "differentiation": 15, "feasibility": 25, "risk": 10, "learning": 20},
            "thresholds": {"T_go": 70.0, "T_no": 50.0, "floor": 1.5},
            "scores": payload["dimension_scores"],
            "weakest_dimension": "competition" if self.verdict_label == "PIVOT" else None,
            "what_would_make_go": [],
            "sensitivity": {"runs": 14, "flipped": 0},
            "versions": {"engine": "m11@v1", "rubrics": "r5", "profile_weights": "w2"},
        }

    async def whatif(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("whatif", payload))
        orig = dict(payload["verdict"])
        orig["version"] = int(orig["version"]) + 1
        orig["score"] = 81.0
        return orig

    async def check_claims(
        self, claims: list[dict[str, Any]], evidence_pool: list[dict[str, Any]]
    ) -> dict[str, Any]:
        self.calls.append(("check_claims", {"claims": claims, "n_pool": len(evidence_pool)}))
        results = [
            {
                "claim": c["text"],
                "verdict": self.claim_verdict,
                "used_evidence_ids": c["evidence_ids"],
                "unknown_ids": [],
                "reason": "Fake check",
                "matched_keywords": [],
            }
            for c in claims
        ]
        return {
            "results": results,
            "overall_supported": self.claim_verdict == "SUPPORTED",
            "unknown_citations": [],
        }

    async def sanitize(self, text: str) -> dict[str, Any]:
        self.calls.append(("sanitize", text))
        return {"clean_text": text, "flagged": False, "matches": []}

    async def approve_check(
        self, action: str, remaining_usd: float, spent_usd: float
    ) -> dict[str, Any]:
        self.calls.append(("approve_check", {"action": action}))
        return {
            "needs_approval": self.approve_needs,
            "estimated_cost_usd": 0.05,
            "reason": "Approval needed" if self.approve_needs else None,
            "would_exceed_budget": False,
            "hard_reject": self.approve_hard_reject,
        }

    async def trace(self, record: dict[str, Any]) -> None:
        self.traces.append(record)

    async def budget_start(self, run_id: str) -> None:
        self.calls.append(("budget_start", run_id))

    async def budget_record(
        self, run_id: str, tokens_in: int, tokens_out: int, cost_usd: float, pages: int = 0
    ) -> None:
        self.calls.append(("budget_record", {"run_id": run_id, "cost_usd": cost_usd}))

    async def budget_check(self, run_id: str) -> dict[str, Any]:
        self.calls.append(("budget_check", run_id))
        return {
            "ok": self.budget_ok,
            "exceeded": [] if self.budget_ok else ["per_run.cost_usd"],
        }


@pytest.fixture()
def fake_clients() -> FakeServiceClients:
    return FakeServiceClients()


@pytest.fixture()
def sample_profile() -> StudentProfile:
    return StudentProfile(
        user_id="u_test",
        skills=["python", "typescript"],
        hours_per_week=15,
        weeks_available=12,
        team_size=2,
        compute="laptop",
        goal="portfolio",
        interests=["edtech", "devtools"],
    )
