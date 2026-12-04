"""Unit tests for cost-based approval_gate."""

from __future__ import annotations

from services.critic.src.approval_gate import Action, needs_approval


def test_deep_search_always_needs_approval() -> None:
    res = needs_approval(Action.DEEP_SEARCH, run_budget_remaining_usd=0.90, run_spent_usd=0.10)
    assert res["needs_approval"] is True
    assert res["would_exceed_budget"] is False
    assert res["hard_reject"] is False


def test_cheap_action_within_budget_auto_approved() -> None:
    res = needs_approval(
        Action.SCOUT_ON_DEMAND, run_budget_remaining_usd=0.90, run_spent_usd=0.10
    )
    assert res["needs_approval"] is False
    assert res["reason"] is None
    assert res["hard_reject"] is False


def test_action_exceeding_remaining_budget_needs_approval() -> None:
    # initial=1.00, remaining=0.05, spent=0.95, est=0.10 -> spent+est=1.05 <= 1.20 (within hard cap, exceeds remaining)
    res = needs_approval(
        Action.LARGE_LLM_CALL, run_budget_remaining_usd=0.05, run_spent_usd=0.95
    )
    assert res["needs_approval"] is True
    assert res["would_exceed_budget"] is True
    assert res["hard_reject"] is False
    assert "would exceed remaining budget" in res["reason"]


def test_over_50_percent_budget_soft_gate() -> None:
    res = needs_approval(
        Action.EXTRA_DEBATE_ROUND, run_budget_remaining_usd=0.40, run_spent_usd=0.60
    )
    assert res["needs_approval"] is True
    assert res["would_exceed_budget"] is False
    assert res["hard_reject"] is False
    assert "50%" in res["reason"]


def test_hard_reject_at_120_percent() -> None:
    # initial=0.50 (remaining=0.0, spent=0.50); cap=0.60; +0.10 -> 0.60, +0.15 or remaining=0.0, spent=0.55 -> 0.65 > 0.66?
    # Let initial=0.40 (remaining=0.0, spent=0.40); hard cap = 0.48; LARGE_LLM_CALL est=0.10 -> 0.50 > 0.48 -> hard_reject
    res = needs_approval(
        Action.LARGE_LLM_CALL, run_budget_remaining_usd=0.0, run_spent_usd=0.40
    )
    assert res["hard_reject"] is True
    assert res["needs_approval"] is True
