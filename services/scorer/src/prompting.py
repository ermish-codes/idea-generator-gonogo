"""Prompt construction and strict JSON + evidence validation for M10."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from schemas.dimension_score import Dimension, DimensionScore
from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile
from services.scorer.src.rubric_loader import RubricSpec

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


def build_scoring_messages(
    dimension: Dimension,
    idea_text: str,
    evidence: list[EvidenceItem],
    profile: StudentProfile,
    rubric: RubricSpec,
    features: dict[str, Any] | None = None,
    retry_reason: str | None = None,
) -> list[dict[str, str]]:
    """Build chat messages matching Guide §6.1 JSONL format + rubric anchors."""
    anchors_txt = "\n".join(
        f"  {lvl}: {rubric.anchors[lvl]}" for lvl in sorted(rubric.anchors, reverse=True)
    )
    ev_lines = "\n".join(
        f"[{item.evidence_id}] ({item.source}, {item.retrieved_at}): {item.quote}"
        for item in evidence
    )
    feat_txt = json.dumps(features or {}, ensure_ascii=True)
    profile_txt = (
        f"skills={profile.skills}, hours_per_week={profile.hours_per_week}, "
        f"weeks_available={profile.weeks_available}, team_size={profile.team_size}, "
        f"compute={profile.compute}, goal={profile.goal}"
    )

    system_msg = (
        f"Score the idea on {dimension} using rubric {rubric.rubric_version}. "
        f"Reply with JSON only containing keys: score (0-5), confidence (0-1), "
        f"evidence_ids (non-empty subset of provided [id]s), reason (short string citing those ids).\n"
        f"Rubric anchors:\n{anchors_txt}"
    )
    user_msg = (
        f"IDEA: {idea_text}\n"
        f"PROFILE: {profile_txt}\n"
        f"FEATURES: {feat_txt}\n"
        f"EVIDENCE:\n{ev_lines}"
    )
    if retry_reason:
        user_msg += (
            f"\nPREVIOUS OUTPUT WAS INVALID ({retry_reason}). "
            f"Return valid JSON only and cite only exact provided evidence IDs."
        )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def parse_and_validate_score(
    raw_text: str,
    dimension: Dimension,
    allowed_evidence_ids: set[str],
    rubric_version: str,
    model_name: str,
    features: dict[str, Any] | None = None,
) -> DimensionScore:
    """Extract JSON from model text and validate against DimensionScore + allowed evidence_ids.

    Note: Checks syntactic membership of every cited ID in allowed_evidence_ids;
    semantic relevance of evidence to the score still requires human or downstream review.
    """
    cleaned = raw_text.strip()
    match = _JSON_BLOCK_RE.search(cleaned)
    if not match:
        raise ValueError("Model output did not contain a JSON object")

    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON from model: {exc}") from exc

    if not isinstance(parsed, dict):
        raise TypeError("Parsed JSON is not an object")

    raw_evidence = parsed.get("evidence_ids")
    if not isinstance(raw_evidence, list) or not raw_evidence:
        raise ValueError("Model must return a non-empty evidence_ids list")

    cited = [str(eid).strip() for eid in raw_evidence if str(eid).strip()]
    if not cited:
        raise ValueError("Model returned empty or blank evidence_ids")

    invalid_ids = [eid for eid in cited if eid not in allowed_evidence_ids]
    if invalid_ids:
        raise ValueError(
            f"Model cited disallowed evidence_ids not in provided evidence: {invalid_ids}"
        )

    try:
        return DimensionScore(
            dimension=dimension,
            score=float(parsed["score"]),
            confidence=float(parsed["confidence"]),
            evidence_ids=cited,
            features=features or {},
            reason=str(parsed.get("reason") or "Evidence-backed score."),
            rubric_version=rubric_version,
            model=model_name,
        )
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise ValueError(f"Schema validation failed: {exc}") from exc
