"""Cost-based human approval gate for expensive orchestrator actions."""

from __future__ import annotations

from enum import Enum
from typing import Any


class Action(str, Enum):
    """Actions subject to budget and human-in-the-loop approval checks."""

    DEEP_SEARCH = "deep_search"
    SCOUT_ON_DEMAND = "scout_on_demand"
    EXTRA_DEBATE_ROUND = "extra_debate_round"
    LARGE_LLM_CALL = "large_llm_call"


ESTIMATED_COSTS: dict[str, float] = {
    "deep_search": 0.05,
    "scout_on_demand": 0.02,
    "extra_debate_round": 0.03,
    "large_llm_call": 0.10,
}


def needs_approval(
    action: Action,
    run_budget_remaining_usd: float,
    run_spent_usd: float,
) -> dict[str, Any]:
    """Determine whether an action requires human approval or hits the 120% hard cap.

    Design note: DEEP_SEARCH always requires approval because multi-hop searches
    are expensive and can loop across external sources.
    """
    est = ESTIMATED_COSTS[action.value]
    initial_budget = run_budget_remaining_usd + run_spent_usd
    would_exceed = est > run_budget_remaining_usd

    hard_cap_limit = initial_budget * 1.2
    hard_reject = (initial_budget <= 0 and est > 0) or (
        (run_spent_usd + est) > hard_cap_limit
    )

    if hard_reject:
        return {
            "needs_approval": True,
            "estimated_cost_usd": est,
            "reason": (
                f"hard cap exceeded: ${run_spent_usd + est:.2f} > "
                f"${hard_cap_limit:.2f}"
            ),
            "would_exceed_budget": True,
            "hard_reject": True,
        }

    if would_exceed:
        return {
            "needs_approval": True,
            "estimated_cost_usd": est,
            "reason": (
                f"would exceed remaining budget: "
                f"${run_budget_remaining_usd:.2f} < ${est:.2f}"
            ),
            "would_exceed_budget": True,
            "hard_reject": False,
        }

    if initial_budget > 0 and run_spent_usd >= 0.5 * initial_budget:
        return {
            "needs_approval": True,
            "estimated_cost_usd": est,
            "reason": "over 50% of budget used",
            "would_exceed_budget": False,
            "hard_reject": False,
        }

    if action == Action.DEEP_SEARCH:
        return {
            "needs_approval": True,
            "estimated_cost_usd": est,
            "reason": "deep_search always requires human approval",
            "would_exceed_budget": False,
            "hard_reject": False,
        }

    return {
        "needs_approval": False,
        "estimated_cost_usd": est,
        "reason": None,
        "would_exceed_budget": False,
        "hard_reject": False,
    }
