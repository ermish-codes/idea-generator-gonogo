"""Unit tests for deterministic claim_checker."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.evidence import EvidenceItem
from services.critic.src.claim_checker import ClaimVerdict, check_claim


def _pool() -> list[EvidenceItem]:
    return [
        EvidenceItem(
            evidence_id="ev_1",
            card_id="card_1",
            quote="Exporting reports is slow and painful on large repositories.",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=1",
            retrieved_at=date(2026, 11, 20),
        ),
        EvidenceItem(
            evidence_id="ev_2",
            card_id="card_2",
            quote="Customers report critical bugs in CSV formatting.",
            source="github",
            url="https://github.com/org/repo/issues/2",
            retrieved_at=date(2026, 11, 21),
        ),
    ]


def test_supported_claim_with_matching_evidence() -> None:
    res = check_claim("Exporting is slow", ["ev_1"], _pool())
    assert res["verdict"] == ClaimVerdict.SUPPORTED.value
    assert res["used_evidence_ids"] == ["ev_1"]
    assert res["unknown_ids"] == []


def test_unsupported_claim_no_keyword_overlap() -> None:
    res = check_claim("Users love export speed", ["ev_2"], _pool())
    assert res["verdict"] == ClaimVerdict.UNSUPPORTED.value
    assert res["matched_keywords"] == []


def test_partial_match() -> None:
    # Tokens >=4: {"exporting", "reports", "slow", "missing", "offline"} (5 tokens)
    # ev_1 has "exporting", "reports", "slow" -> 3/5 = 0.60; use 5 tokens with 2 matching -> 0.40
    res = check_claim(
        "Exporting reports lacks offline encryption",
        ["ev_1"],
        _pool(),
    )
    assert res["verdict"] == ClaimVerdict.PARTIAL.value


def test_no_evidence_when_cited_ids_empty() -> None:
    res = check_claim("Export is too slow", [], _pool())
    assert res["verdict"] == ClaimVerdict.NO_EVIDENCE.value
    assert res["used_evidence_ids"] == []


def test_hallucinated_citation() -> None:
    res = check_claim("Export is slow", ["fake_id_999"], _pool())
    assert res["verdict"] == ClaimVerdict.UNSUPPORTED.value
    assert res["unknown_ids"] == ["fake_id_999"]


def test_determinism() -> None:
    pool = _pool()
    r1 = check_claim("Exporting reports is slow", ["ev_1"], pool)
    r2 = check_claim("Exporting reports is slow", ["ev_1"], pool)
    assert r1 == r2


def test_matched_keywords_populated() -> None:
    res = check_claim("Exporting reports is slow", ["ev_1"], _pool())
    assert "exporting" in res["matched_keywords"]
    assert "reports" in res["matched_keywords"]
    assert "slow" in res["matched_keywords"]
