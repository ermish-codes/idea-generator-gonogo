"""Deterministic feature extraction from EvidenceItem[] and StudentProfile."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile

_COMPLAINT_KEYWORDS: tuple[str, ...] = (
    "slow",
    "broken",
    "hate",
    "frustrat",
    "annoying",
    "wish",
    "need",
    "can't",
    "cannot",
    "missing",
)
_GAP_KEYWORDS: tuple[str, ...] = (
    "missing",
    "no",
    "lack",
    "wish",
    "would be great",
    "need",
)
_LEGAL_KEYWORDS: tuple[str, ...] = (
    "legal",
    "gdpr",
    "copyright",
    "patent",
    "privacy",
    "tos",
    "terms",
    "liability",
)
_SAFETY_KEYWORDS: tuple[str, ...] = (
    "safety",
    "harm",
    "abuse",
    "dangerous",
)


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(kw in lowered for kw in keywords)


def estimate_effort_hours(profile: StudentProfile) -> float:
    """Estimate MVP effort hours from student profile.

    Formula:
      base_hours = 80.0 (standard single-MVP baseline)
      skills_penalty = 20.0 if len(skills) < 2 else (10.0 if len(skills) == 2 else 0.0)
      compute_penalty = 15.0 if (compute == 'laptop' and ml/ai in interests) else 0.0
      team_divisor = max(1, profile.team_size) ** 0.7 (sub-linear team speedup)
      estimated_effort_hours = round((base_hours + skills_penalty + compute_penalty) / team_divisor, 1)
    """
    base_hours = 80.0
    if len(profile.skills) < 2:
        skills_penalty = 20.0
    elif len(profile.skills) == 2:
        skills_penalty = 10.0
    else:
        skills_penalty = 0.0

    interests_lower = " ".join(profile.interests).lower()
    compute_penalty = (
        15.0
        if profile.compute == "laptop" and ("ml" in interests_lower or "ai" in interests_lower)
        else 0.0
    )
    team_divisor = float(max(1, profile.team_size)) ** 0.7
    return float(round((base_hours + skills_penalty + compute_penalty) / team_divisor, 1))


def compute_features(
    evidence: list[EvidenceItem],
    profile: StudentProfile,
    dimension: str,
    extra_features: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute dimension-specific deterministic features from evidence and profile."""
    extra = extra_features or {}
    features: dict[str, Any] = {
        "n_sources": len({item.card_id for item in evidence}),
        "n_platforms": len({item.source for item in evidence}),
        "n_quotes": len(evidence),
    }

    if dimension == "demand_pain":
        features["complaint_count"] = sum(
            1 for item in evidence if _contains_any(item.quote, _COMPLAINT_KEYWORDS)
        )
        features["trend_growth"] = float(extra.get("trend_growth", 0.0))
    elif dimension == "competition":
        features["n_direct_competitors"] = int(extra.get("n_direct_competitors", 0))
        features["n_indirect_competitors"] = int(extra.get("n_indirect_competitors", 0))
    elif dimension == "differentiation":
        features["gap_count"] = sum(
            1 for item in evidence if _contains_any(item.quote, _GAP_KEYWORDS)
        )
    elif dimension == "feasibility":
        features["estimated_effort_hours"] = estimate_effort_hours(profile)
    elif dimension == "risk":
        features["has_legal_mention"] = any(
            _contains_any(item.quote, _LEGAL_KEYWORDS) for item in evidence
        )
        features["has_safety_mention"] = any(
            _contains_any(item.quote, _SAFETY_KEYWORDS) for item in evidence
        )
    elif dimension == "learning":
        combined_text = " ".join(item.quote.lower() for item in evidence)
        features["skill_match_count"] = sum(
            1 for skill in profile.skills if skill.lower() in combined_text
        )
        features["interest_match_count"] = sum(
            1 for interest in profile.interests if interest.lower() in combined_text
        )
    else:
        raise ValueError(f"Unknown dimension '{dimension}'")

    return features
