"""Deterministic evidence-backed claim verification (no LLM)."""

from __future__ import annotations

import re
import sys
from enum import Enum
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.evidence import EvidenceItem

STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "a",
        "an",
        "is",
        "of",
        "to",
        "in",
        "for",
        "and",
        "or",
        "on",
        "at",
        "by",
        "with",
        "from",
        "this",
        "that",
    }
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class ClaimVerdict(str, Enum):
    """Deterministic claim support classification."""

    SUPPORTED = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    PARTIAL = "PARTIAL"
    NO_EVIDENCE = "NO_EVIDENCE"


def _extract_tokens(text: str) -> set[str]:
    """Extract lowercase tokens of length >= 4 excluding STOPWORDS."""
    return {
        tok
        for tok in _TOKEN_RE.findall(text.lower())
        if len(tok) >= 4 and tok not in STOPWORDS
    }


def check_claim(
    claim: str,
    cited_ids: list[str],
    evidence_pool: list[EvidenceItem],
) -> dict[str, Any]:
    """Deterministically verify whether a claim is supported by cited EvidenceItems.

    Pure keyword-overlap verification with zero LLM calls.
    """
    if not cited_ids:
        return {
            "claim": claim,
            "verdict": ClaimVerdict.NO_EVIDENCE.value,
            "used_evidence_ids": [],
            "unknown_ids": [],
            "reason": "No evidence IDs cited for claim.",
            "matched_keywords": [],
        }

    pool_map: dict[str, EvidenceItem] = {ev.evidence_id: ev for ev in evidence_pool}
    unknown_ids = [cid for cid in cited_ids if cid not in pool_map]
    used_items = [pool_map[cid] for cid in cited_ids if cid in pool_map]
    used_ids = [ev.evidence_id for ev in used_items]

    if unknown_ids:
        return {
            "claim": claim,
            "verdict": ClaimVerdict.UNSUPPORTED.value,
            "used_evidence_ids": used_ids,
            "unknown_ids": unknown_ids,
            "reason": f"Hallucinated citation(s) not in evidence pool: {unknown_ids}",
            "matched_keywords": [],
        }

    claim_tokens = _extract_tokens(claim)
    if not claim_tokens:
        return {
            "claim": claim,
            "verdict": ClaimVerdict.UNSUPPORTED.value,
            "used_evidence_ids": used_ids,
            "unknown_ids": [],
            "reason": "Claim contains no verifiable content tokens (length >= 4).",
            "matched_keywords": [],
        }

    overlaps: list[float] = []
    matched_keywords: set[str] = set()
    for ev in used_items:
        ev_tokens = _extract_tokens(ev.quote)
        hits = claim_tokens & ev_tokens
        matched_keywords.update(hits)
        overlaps.append(len(hits) / len(claim_tokens))

    avg_overlap = sum(overlaps) / len(overlaps)
    if avg_overlap >= 0.6:
        verdict = ClaimVerdict.SUPPORTED
        reason = f"Average keyword overlap {avg_overlap:.2f} >= 0.60."
    elif avg_overlap >= 0.3:
        verdict = ClaimVerdict.PARTIAL
        reason = f"Average keyword overlap {avg_overlap:.2f} in [0.30, 0.60)."
    else:
        verdict = ClaimVerdict.UNSUPPORTED
        reason = f"Average keyword overlap {avg_overlap:.2f} < 0.30."

    return {
        "claim": claim,
        "verdict": verdict.value,
        "used_evidence_ids": used_ids,
        "unknown_ids": [],
        "reason": reason,
        "matched_keywords": sorted(matched_keywords),
    }
