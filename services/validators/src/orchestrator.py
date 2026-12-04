"""Parallel orchestrator for the 4 validation scorers covering all 6 dimensions."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.dimension_score import DimensionScore
from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile
from services.validators.src.llm_adapter import LLMClient, get_client
from services.validators.src.scorer import AbstainException, Scorer

CANONICAL_DIMENSIONS: tuple[str, ...] = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
_ORDER_INDEX: dict[str, int] = {dim: idx for idx, dim in enumerate(CANONICAL_DIMENSIONS)}
DEFAULT_RUBRIC_DIR = _REPO_ROOT / "rubrics"


async def run_all_scorers_detailed(
    idea_text: str,
    profile: StudentProfile,
    evidence: list[EvidenceItem],
    *,
    llm: LLMClient | None = None,
    rubric_dir: Path | None = None,
) -> tuple[list[DimensionScore], list[dict[str, str]]]:
    """Run all 4 scorers in parallel and return (sorted_scores, abstains)."""
    client = llm or get_client()
    r_dir = rubric_dir or DEFAULT_RUBRIC_DIR
    semaphore = asyncio.Semaphore(4)

    scorer_specs: list[list[str]] = [
        ["demand_pain"],
        ["competition", "differentiation"],
        ["feasibility", "learning"],
        ["risk"],
    ]
    scorers = [
        Scorer(dims, r_dir, client, semaphore=semaphore) for dims in scorer_specs
    ]

    outcomes = await asyncio.gather(
        *(s.score(idea_text, profile, evidence) for s in scorers),
        return_exceptions=True,
    )

    collected: list[DimensionScore] = []
    abstains: list[dict[str, str]] = []

    for dims, scorer, outcome in zip(scorer_specs, scorers, outcomes, strict=True):
        if isinstance(outcome, AbstainException):
            for dim in dims:
                abstains.append({"dimension": dim, "reason": outcome.reason or "abstained"})
            print(
                json.dumps(
                    {
                        "ts": datetime.now(UTC).isoformat(),
                        "event": "scorer_abstain",
                        "dimensions": dims,
                        "reason": outcome.reason,
                    }
                ),
                flush=True,
            )
        elif isinstance(outcome, BaseException):
            err_reason = str(outcome) or type(outcome).__name__
            for dim in dims:
                abstains.append({"dimension": dim, "reason": err_reason})
            print(
                json.dumps(
                    {
                        "ts": datetime.now(UTC).isoformat(),
                        "event": "scorer_error",
                        "dimensions": dims,
                        "error": err_reason,
                    }
                ),
                flush=True,
            )
        else:
            collected.extend(outcome)
            for item in scorer.abstains:
                abstains.append(
                    {
                        "dimension": item["dimension"],
                        "reason": item["reason"] or "abstained",
                    }
                )

    collected.sort(key=lambda item: _ORDER_INDEX.get(item.dimension, 999))
    if not abstains:
        assert len(collected) == len(CANONICAL_DIMENSIONS)
    return collected, abstains


async def run_all_scorers(
    idea_text: str,
    profile: StudentProfile,
    evidence: list[EvidenceItem],
    *,
    llm: LLMClient | None = None,
    rubric_dir: Path | None = None,
) -> list[DimensionScore]:
    """Run all 4 scorers in parallel and return canonically ordered DimensionScores."""
    scores, _ = await run_all_scorers_detailed(
        idea_text,
        profile,
        evidence,
        llm=llm,
        rubric_dir=rubric_dir,
    )
    return scores
