"""Rubric-based LLM Scorer with strict schema & evidence-ID validation."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml  # type: ignore[import-untyped]

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.dimension_score import DimensionScore
from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile
from services.validators.src.feature_extraction import compute_features
from services.validators.src.llm_adapter import LLMClient

MAX_EVIDENCE_PER_PROMPT = 5

_SYSTEM_PROMPT = """You are a strict evidence-based rubric scorer. Return ONLY JSON: {"score": float 0-5, "confidence": float 0-1, "evidence_ids": [str], "reason": str}.

Rules:
- Score ONLY using the rubric anchors and evidence provided.
- Every score MUST cite at least one evidence_id from the input.
- If evidence is weak, set low confidence.
- Never invent evidence ids.
- The "reason" field MUST explain WHY this score was chosen by referencing SPECIFIC evidence content. Do NOT copy the anchor text verbatim.

Good reason: "Three HN threads explicitly complain about slow export; two GitHub issues add the same complaint but no growth signal over 6 months → score 3."
Bad reason: "Two or three independent sources show the problem on 2 platforms, no clear growth." (this is just the anchor copied)
"""


class AbstainException(Exception):
    """Raised when a scorer must abstain due to missing or invalid evidence/output."""

    def __init__(self, reason: str, dimension: str = "") -> None:
        self.reason = reason
        self.dimension = dimension
        super().__init__(reason)


class ScorerError(Exception):
    """Raised when a scorer encounters an unrecoverable runtime failure."""


class FabricatedEvidenceError(ValueError):
    """Raised when the LLM cites evidence IDs not present in the input."""


def load_rubric(rubric_dir: Path, dimension: str) -> dict[str, Any]:
    """Load and validate a dimension YAML rubric."""
    path = rubric_dir / f"{dimension}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ScorerError(f"Invalid rubric YAML for {dimension}")
    return data


def _validate_llm_output(
    raw: Any,
    valid_evidence_ids: set[str],
) -> tuple[float, float, list[str], str]:
    if not isinstance(raw, dict):
        raise TypeError("Response must be a JSON object")

    if "score" not in raw or "confidence" not in raw or "evidence_ids" not in raw:
        raise ValueError("Missing required fields (score, confidence, evidence_ids)")

    score = float(raw["score"])
    if not (0.0 <= score <= 5.0):
        raise ValueError(f"score {score} out of range [0, 5]")

    confidence = float(raw["confidence"])
    if not (0.0 <= confidence <= 1.0):
        raise ValueError(f"confidence {confidence} out of range [0, 1]")

    ev_ids_raw = raw["evidence_ids"]
    if not isinstance(ev_ids_raw, list) or len(ev_ids_raw) == 0:
        raise ValueError("evidence_ids must be a non-empty list")

    ev_ids = [str(item) for item in ev_ids_raw]
    fabricated = [eid for eid in ev_ids if eid not in valid_evidence_ids]
    if fabricated:
        raise FabricatedEvidenceError(
            f"Fabricated evidence_ids — LLM cited unknown evidence ids: {fabricated}"
        )

    reason = str(raw.get("reason", "")).strip() or "Scored against rubric anchors."
    return score, confidence, ev_ids, reason


def _select_prompt_evidence(evidence: list[EvidenceItem]) -> list[EvidenceItem]:
    """Trim evidence to top MAX_EVIDENCE_PER_PROMPT items sorted by quote length desc."""
    return sorted(evidence, key=lambda ev: len(ev.quote), reverse=True)[
        :MAX_EVIDENCE_PER_PROMPT
    ]


def _build_user_prompt(
    dimension: str,
    rubric: dict[str, Any],
    idea_text: str,
    profile: StudentProfile,
    features: dict[str, Any],
    prompt_evidence: list[EvidenceItem],
) -> str:
    anchors = rubric.get("anchors", {})
    anchors_text = "\n".join(
        f"- {k}: {v}" for k, v in sorted(anchors.items(), key=lambda x: str(x[0]))
    )
    evidence_lines = "\n".join(
        f"[{ev.evidence_id}] ({ev.source}, {ev.url}) {ev.quote}"
        for ev in prompt_evidence
    )
    version = rubric.get("version", 1)
    return (
        f"DIMENSION: {dimension}\n"
        f"RUBRIC (v{version}):\n{anchors_text}\n\n"
        f"IDEA: {idea_text}\n\n"
        f"STUDENT PROFILE: {profile.model_dump_json()}\n\n"
        f"COMPUTED FEATURES: {json.dumps(features)}\n\n"
        f"EVIDENCE (cite by evidence_id):\n{evidence_lines}\n\n"
        "Return JSON only."
    )


class Scorer:
    """Scores one or more dimensions in parallel using versioned YAML rubrics."""

    def __init__(
        self,
        dimensions: list[str],
        rubric_dir: Path,
        llm: LLMClient,
        semaphore: asyncio.Semaphore | None = None,
    ) -> None:
        self.dimensions = dimensions
        self.rubric_dir = rubric_dir
        self.llm = llm
        self.semaphore = semaphore
        self.abstains: list[dict[str, str]] = []

    async def _call_llm(
        self,
        system: str,
        user: str,
        schema: dict[str, Any],
        dimension: str,
    ) -> dict[str, Any]:
        if self.semaphore is not None:
            async with self.semaphore:
                return await self.llm.complete(system, user, schema, dimension=dimension)
        return await self.llm.complete(system, user, schema, dimension=dimension)

    async def _score_dimension(
        self,
        dimension: str,
        idea_text: str,
        profile: StudentProfile,
        evidence: list[EvidenceItem],
    ) -> DimensionScore:
        rubric = load_rubric(self.rubric_dir, dimension)
        features = compute_features(evidence, profile, dimension)
        prompt_evidence = _select_prompt_evidence(evidence)
        valid_ids = {ev.evidence_id for ev in evidence}
        user_prompt = _build_user_prompt(
            dimension, rubric, idea_text, profile, features, prompt_evidence
        )
        raw_schema = rubric.get("output_schema", {})
        output_schema: dict[str, Any] = (
            dict(raw_schema)
            if isinstance(raw_schema, dict)
            else {"fields": raw_schema}
        )

        first_error: str | None = None
        last_error: str | None = None
        last_fabricated: str | None = None

        for attempt in range(2):
            prompt = (
                user_prompt
                if attempt == 0
                else (
                    f"{user_prompt}\n\nYour previous response was invalid: {last_error}. "
                    "Return valid JSON only."
                )
            )
            try:
                raw = await self._call_llm(
                    _SYSTEM_PROMPT, prompt, output_schema, dimension
                )
                score_val, conf_val, ev_ids, reason = _validate_llm_output(
                    raw, valid_ids
                )
                model_name = str(
                    getattr(self.llm, "model", None)
                    or getattr(getattr(self.llm, "primary", None), "model", "ollama")
                )
                version = rubric.get("version", 1)
                return DimensionScore(
                    dimension=dimension,  # type: ignore[arg-type]
                    score=score_val,
                    confidence=conf_val,
                    evidence_ids=ev_ids,
                    features=features,
                    reason=reason,
                    rubric_version=f"{dimension}@v{version}",
                    model=model_name,
                )
            except (TimeoutError, httpx.TimeoutException) as exc:
                timeout_s = int(getattr(self.llm, "timeout_seconds", 240))
                msg = str(exc)
                reason_str = (
                    msg
                    if msg.startswith("scorer timeout after")
                    else f"scorer timeout after {timeout_s}s"
                )
                raise AbstainException(reason_str, dimension=dimension) from exc
            except FabricatedEvidenceError as exc:
                last_error = str(exc)
                last_fabricated = str(exc)
                if first_error is None:
                    first_error = last_error
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                last_error = str(exc) or type(exc).__name__
                if first_error is None:
                    first_error = last_error

        if last_fabricated is not None:
            raise AbstainException(last_fabricated, dimension=dimension)

        raise AbstainException(
            f"invalid JSON after 2 attempts: {first_error or last_error or 'unknown error'}",
            dimension=dimension,
        )

    async def score(
        self,
        idea_text: str,
        profile: StudentProfile,
        evidence: list[EvidenceItem],
    ) -> list[DimensionScore]:
        """Score all dimensions owned by this Scorer in parallel."""
        self.abstains = []
        if len(evidence) == 0:
            self.abstains = [
                {"dimension": dim, "reason": "no evidence items provided"}
                for dim in self.dimensions
            ]
            if len(self.dimensions) == 1:
                raise AbstainException(
                    "no evidence items provided", dimension=self.dimensions[0]
                )
            return []

        outcomes = await asyncio.gather(
            *(
                self._score_dimension(dim, idea_text, profile, evidence)
                for dim in self.dimensions
            ),
            return_exceptions=True,
        )

        results: list[DimensionScore] = []
        for dim, outcome in zip(self.dimensions, outcomes, strict=True):
            if isinstance(outcome, AbstainException):
                self.abstains.append({"dimension": dim, "reason": outcome.reason})
                print(
                    json.dumps(
                        {
                            "ts": datetime.now(UTC).isoformat(),
                            "event": "dimension_abstain",
                            "dimension": dim,
                            "reason": outcome.reason,
                        }
                    ),
                    flush=True,
                )
            elif isinstance(outcome, BaseException):
                reason = str(outcome) or type(outcome).__name__
                self.abstains.append({"dimension": dim, "reason": reason})
                print(
                    json.dumps(
                        {
                            "ts": datetime.now(UTC).isoformat(),
                            "event": "dimension_error",
                            "dimension": dim,
                            "reason": reason,
                        }
                    ),
                    flush=True,
                )
            else:
                results.append(outcome)

        if len(self.dimensions) == 1 and self.abstains:
            raise AbstainException(
                self.abstains[0]["reason"], dimension=self.dimensions[0]
            )

        return results
