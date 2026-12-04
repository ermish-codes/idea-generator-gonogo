"""Unit tests for per-run and rolling-window BudgetTracker."""

from __future__ import annotations

from services.agentops.src.budget import BudgetTracker


def _budgets() -> dict[str, object]:
    return {
        "per_run": {
            "max_tokens_in": 1000,
            "max_tokens_out": 500,
            "max_pages_fetched": 10,
            "max_steps": 5,
            "max_cost_usd": 1.00,
            "max_llm_calls": 10,
        },
        "per_hour": {"max_cost_usd": 2.00},
        "per_day": {"max_cost_usd": 3.00},
        "warn_at_percent": 80,
        "hard_stop_at_percent": 100,
    }


def test_start_and_record() -> None:
    bt = BudgetTracker(_budgets())
    bt.start_run("r1")
    bt.record_step("r1", tokens_in=100, tokens_out=50, cost_usd=0.10, pages=2)
    bt.record_llm_call("r1", cost_usd=0.05)
    s = bt.summary("r1")
    assert s["tokens_in"] == 100
    assert s["tokens_out"] == 50
    assert s["pages"] == 2
    assert s["steps"] == 1
    assert s["llm_calls"] == 1
    assert s["spent_usd"] == 0.15


def test_check_ok_within_limits() -> None:
    bt = BudgetTracker(_budgets())
    bt.start_run("r_ok")
    bt.record_step("r_ok", 100, 50, 0.10)
    res = bt.check("r_ok")
    assert res["ok"] is True
    assert res["exceeded"] == []


def test_check_blocks_when_steps_exceeded() -> None:
    bt = BudgetTracker(_budgets())
    bt.start_run("r_steps")
    for _ in range(5):
        bt.record_step("r_steps", 10, 5, 0.01)
    res = bt.check("r_steps")
    assert res["ok"] is False
    assert "per_run.steps" in res["exceeded"]


def test_check_blocks_when_cost_exceeded() -> None:
    bt = BudgetTracker(_budgets())
    bt.start_run("r_cost")
    bt.record_step("r_cost", 10, 5, 1.05)
    res = bt.check("r_cost")
    assert res["ok"] is False
    assert "per_run.cost_usd" in res["exceeded"]


def test_per_hour_rolling_window() -> None:
    now = [10_000.0]
    bt = BudgetTracker(_budgets(), clock=lambda: now[0])
    bt.start_run("r_h1")
    bt.record_step("r_h1", 10, 5, 1.50)
    # 3601s later -> old event drops out of 1h window
    now[0] += 3601.0
    bt.start_run("r_h2")
    bt.record_step("r_h2", 10, 5, 0.90)
    assert bt.check("r_h2")["ok"] is True


def test_per_day_rolling_window() -> None:
    now = [100_000.0]
    bt = BudgetTracker(_budgets(), clock=lambda: now[0])
    for i in range(3):
        bt.start_run(f"r_d{i}")
        bt.record_step(f"r_d{i}", 10, 5, 0.90)
        now[0] += 4000.0  # outside 1h window, inside 24h window (total 2.70 < 3.00)
    bt.start_run("r_d3")
    allowed, reason = bt.can_proceed("r_d3", next_cost=0.40)
    assert allowed is False
    assert reason == "budget exceeded: per_day.cost_usd"


def test_warn_threshold_at_80_percent() -> None:
    bt = BudgetTracker(_budgets())
    bt.start_run("r_warn")
    for _ in range(4):  # 4/5 = 80%
        bt.record_step("r_warn", 10, 5, 0.01)
    res = bt.check("r_warn")
    assert res["ok"] is True
    assert "per_run.steps" in res["warnings"]


def test_hard_stop_at_100_percent() -> None:
    bt = BudgetTracker(_budgets())
    bt.start_run("r_hard")
    bt.record_step("r_hard", 10, 5, 1.00)  # 100% of max_cost_usd
    allowed, reason = bt.can_proceed("r_hard")
    assert allowed is False
    assert reason is not None and "budget exceeded" in reason


def test_can_proceed_with_next_cost_prediction() -> None:
    bt = BudgetTracker(_budgets())
    bt.start_run("r_pred")
    bt.record_step("r_pred", 10, 5, 0.85)
    allowed, reason = bt.can_proceed("r_pred", next_cost=0.20)
    assert allowed is False
    assert reason == "budget exceeded: per_run.cost_usd"


def test_summary_returns_all_counters() -> None:
    bt = BudgetTracker(_budgets())
    bt.start_run("r_sum")
    bt.record_step("r_sum", 200, 100, 0.25, pages=3)
    s = bt.summary("r_sum")
    assert set(s.keys()) >= {
        "run_id",
        "spent_usd",
        "tokens_in",
        "tokens_out",
        "pages",
        "steps",
        "llm_calls",
        "percent_of",
    }
    bt.finish_run("r_sum")
