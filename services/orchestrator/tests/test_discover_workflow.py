"""Unit tests for the Discover workflow."""

from __future__ import annotations

from typing import Any

import pytest

from schemas.profile import StudentProfile
from services.orchestrator.src.events import EventBus
from services.orchestrator.src.state_machine import RunContext, WorkflowKind
from services.orchestrator.src.workflows.discover import run_discover


async def _mock_llm(prompt: str, system: str) -> dict[str, Any]:
    _ = system
    if "Propose 5" in prompt:
        return {
            "ideas": [
                {"title": f"Idea {i}", "problem": f"Slow export {i}", "customer": "devs", "gap_evidence_query": "slow export"}
                for i in range(1, 6)
            ]
        }
    return {"objections": [{"claim": "Existing tools already solve this"}]}


@pytest.mark.asyncio
async def test_discover_ideator_produces_ideas(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    ctx = RunContext("run_d1", WorkflowKind.DISCOVER, sample_profile, niche="devtools")
    res = await run_discover(ctx, fake_clients, EventBus(), llm_fn=_mock_llm)
    assert len(res["survivors"]) >= 1
    assert res["niche"] == "devtools"


@pytest.mark.asyncio
async def test_discover_debate_rounds_cap_at_3(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    # UNSUPPORTED objections keep all 5 survivors -> runs all 3 rounds and stops at 3
    fake_clients.claim_verdict = "UNSUPPORTED"
    ctx = RunContext("run_d2", WorkflowKind.DISCOVER, sample_profile, niche="devtools")
    res = await run_discover(ctx, fake_clients, EventBus(), llm_fn=_mock_llm)
    assert res["rounds"] == 3


@pytest.mark.asyncio
async def test_discover_skeptic_drops_ideas_with_evidence(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    # SUPPORTED objections drop ideas (keeping fallback top 1 so list is never empty)
    fake_clients.claim_verdict = "SUPPORTED"
    ctx = RunContext("run_d3", WorkflowKind.DISCOVER, sample_profile, niche="edtech")
    res = await run_discover(ctx, fake_clients, EventBus(), llm_fn=_mock_llm)
    assert len(res["survivors"]) == 1


@pytest.mark.asyncio
async def test_discover_validates_survivors(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    fake_clients.claim_verdict = "UNSUPPORTED"
    ctx = RunContext("run_d4", WorkflowKind.DISCOVER, sample_profile, niche="devtools")
    res = await run_discover(ctx, fake_clients, EventBus(), llm_fn=_mock_llm)
    assert len(res["survivors"]) == 3
    assert all("verdict_payload" in s for s in res["survivors"])


@pytest.mark.asyncio
async def test_discover_returns_ranked_list(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    scores_by_idea = {"disc_1": 65.0, "disc_2": 82.0, "disc_3": 71.0}

    async def _varied_verdict(payload: dict[str, Any]) -> dict[str, Any]:
        val = scores_by_idea.get(str(payload["idea_id"]), 70.0)
        return {
            "idea_id": payload["idea_id"],
            "version": 1,
            "run_id": payload["run_id"],
            "verdict": "GO" if val >= 70 else "PIVOT",
            "stability": "STABLE",
            "score": val,
            "confidence": 0.85,
            "gates": {"evidence": "pass", "feasibility": "pass", "risk": "pass", "duplicate": "pass"},
            "weights": {},
            "thresholds": {},
            "scores": payload["dimension_scores"],
            "weakest_dimension": None,
            "what_would_make_go": [],
            "sensitivity": {"runs": 14, "flipped": 0},
            "versions": {"engine": "m11@v1", "rubrics": "r5", "profile_weights": "w2"},
        }

    fake_clients.claim_verdict = "UNSUPPORTED"
    fake_clients.verdict = _varied_verdict
    ctx = RunContext("run_d5", WorkflowKind.DISCOVER, sample_profile, niche="devtools")
    res = await run_discover(ctx, fake_clients, EventBus(), llm_fn=_mock_llm)
    ranked_scores = [s["score"] for s in res["survivors"]]
    assert ranked_scores == [82.0, 71.0, 65.0]
