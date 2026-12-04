"""Per-run and rolling-window (hour/day) budget tracker."""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import redis
import yaml  # type: ignore[import-untyped]

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def load_budgets_yaml(path: Path | None = None) -> dict[str, Any]:
    """Load budgets configuration from config/budgets.yaml."""
    cfg_path = path or (_REPO_ROOT / "config" / "budgets.yaml")
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError("Invalid budgets.yaml")
    return data


@dataclass
class _RunCounters:
    tokens_in: int = 0
    tokens_out: int = 0
    pages: int = 0
    steps: int = 0
    llm_calls: int = 0
    spent_usd: float = 0.0


class BudgetTracker:
    """Tracks per-run, rolling-hour, and rolling-day budgets.

    Rolling-window cost events are stored in Redis (sorted set/list) when a
    redis_client is provided, or in an in-memory list fallback otherwise.
    """

    def __init__(
        self,
        budgets: dict[str, Any] | None = None,
        redis_client: Any = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.budgets = budgets if budgets is not None else load_budgets_yaml()
        self.redis = redis_client
        self._clock = clock or time.time
        self._runs: dict[str, _RunCounters] = {}
        self._cost_events: list[tuple[float, float]] = []

    def start_run(self, run_id: str) -> None:
        """Initialize counters for a new run."""
        self._runs[run_id] = _RunCounters()

    def _ensure_run(self, run_id: str) -> _RunCounters:
        if run_id not in self._runs:
            self._runs[run_id] = _RunCounters()
        return self._runs[run_id]

    def _record_cost_event(self, cost_usd: float) -> None:
        if cost_usd <= 0.0:
            return
        now = self._clock()
        self._cost_events.append((now, cost_usd))
        cutoff = now - 86400.0
        self._cost_events = [(ts, c) for ts, c in self._cost_events if ts >= cutoff]
        if self.redis is not None:
            try:
                self.redis.rpush(
                    "idea_validator:budget:cost_events",
                    json.dumps({"ts": now, "cost": cost_usd}),
                )
            except (redis.RedisError, OSError) as exc:
                print(json.dumps({"event": "budget_redis_error", "error": str(exc)}), flush=True)

    def _window_spent(self, window_seconds: float) -> float:
        cutoff = self._clock() - window_seconds
        return sum(cost for ts, cost in self._cost_events if ts >= cutoff)

    def record_step(
        self,
        run_id: str,
        tokens_in: int,
        tokens_out: int,
        cost_usd: float,
        pages: int = 0,
    ) -> None:
        """Record resource consumption for one agent step."""
        c = self._ensure_run(run_id)
        c.tokens_in += tokens_in
        c.tokens_out += tokens_out
        c.pages += pages
        c.steps += 1
        c.spent_usd = round(c.spent_usd + cost_usd, 6)
        self._record_cost_event(cost_usd)

    def record_llm_call(self, run_id: str, cost_usd: float) -> None:
        """Record one LLM call and its cost."""
        c = self._ensure_run(run_id)
        c.llm_calls += 1
        c.spent_usd = round(c.spent_usd + cost_usd, 6)
        self._record_cost_event(cost_usd)

    def check(self, run_id: str) -> dict[str, Any]:
        """Check current usage against per-run, per-hour, and per-day limits."""
        c = self._ensure_run(run_id)
        per_run = self.budgets.get("per_run", {})
        per_hour = self.budgets.get("per_hour", {})
        per_day = self.budgets.get("per_day", {})
        warn_pct = float(self.budgets.get("warn_at_percent", 80))
        hard_pct = float(self.budgets.get("hard_stop_at_percent", 100))

        hour_spent = self._window_spent(3600.0)
        day_spent = self._window_spent(86400.0)

        checks: dict[str, tuple[float, float]] = {
            "per_run.tokens_in": (float(c.tokens_in), float(per_run.get("max_tokens_in", 200000))),
            "per_run.tokens_out": (float(c.tokens_out), float(per_run.get("max_tokens_out", 50000))),
            "per_run.pages": (float(c.pages), float(per_run.get("max_pages_fetched", 100))),
            "per_run.steps": (float(c.steps), float(per_run.get("max_steps", 200))),
            "per_run.cost_usd": (float(c.spent_usd), float(per_run.get("max_cost_usd", 2.0))),
            "per_run.llm_calls": (float(c.llm_calls), float(per_run.get("max_llm_calls", 100))),
            "per_hour.cost_usd": (float(hour_spent), float(per_hour.get("max_cost_usd", 10.0))),
            "per_day.cost_usd": (float(day_spent), float(per_day.get("max_cost_usd", 50.0))),
        }

        exceeded: list[str] = []
        warnings: list[str] = []
        percent_used: dict[str, float] = {}

        for name, (used, limit) in checks.items():
            pct = round((used / limit) * 100.0, 2) if limit > 0 else 100.0
            percent_used[name] = pct
            if pct >= hard_pct:
                exceeded.append(name)
            elif pct >= warn_pct:
                warnings.append(name)

        return {
            "ok": len(exceeded) == 0,
            "exceeded": exceeded,
            "warnings": warnings,
            "percent_used": percent_used,
        }

    def can_proceed(self, run_id: str, next_cost: float = 0.0) -> tuple[bool, str | None]:
        """Predict whether the next operation is allowed under all budget limits."""
        status = self.check(run_id)
        if not status["ok"]:
            return False, f"budget exceeded: {status['exceeded'][0]}"

        c = self._ensure_run(run_id)
        per_run_max = float(self.budgets.get("per_run", {}).get("max_cost_usd", 2.0))
        per_hour_max = float(self.budgets.get("per_hour", {}).get("max_cost_usd", 10.0))
        per_day_max = float(self.budgets.get("per_day", {}).get("max_cost_usd", 50.0))

        if c.spent_usd + next_cost > per_run_max:
            return False, "budget exceeded: per_run.cost_usd"
        if self._window_spent(3600.0) + next_cost > per_hour_max:
            return False, "budget exceeded: per_hour.cost_usd"
        if self._window_spent(86400.0) + next_cost > per_day_max:
            return False, "budget exceeded: per_day.cost_usd"

        return True, None

    def summary(self, run_id: str) -> dict[str, Any]:
        """Return full counter summary and percentage of each limit."""
        c = self._ensure_run(run_id)
        check_res = self.check(run_id)
        return {
            "run_id": run_id,
            "spent_usd": c.spent_usd,
            "tokens_in": c.tokens_in,
            "tokens_out": c.tokens_out,
            "pages": c.pages,
            "steps": c.steps,
            "llm_calls": c.llm_calls,
            "percent_of": check_res["percent_used"],
        }

    def finish_run(self, run_id: str) -> None:
        """Log final run budget summary (and persist to traces_index if configured)."""
        payload = {
            "ts": datetime.now(UTC).isoformat(),
            "event": "budget_finish_run",
            "summary": self.summary(run_id),
        }
        print(json.dumps(payload), flush=True)
