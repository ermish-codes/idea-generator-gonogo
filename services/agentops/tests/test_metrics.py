"""Unit tests for Prometheus metrics helpers."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.trace import TraceRecord
from services.agentops.src.metrics import (
    AGENTOPS_STEPS_TOTAL,
    AGENTOPS_VERDICT_LATENCY_SECONDS,
    AGENTOPS_VERDICTS_TOTAL,
    increment_step,
    record_verdict,
)


def test_increment_step_increments_counter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    before = AGENTOPS_STEPS_TOTAL.labels(
        run_id="run_m1", agent="demand_pain", kind="llm_call"
    )._value.get()
    rec = TraceRecord(
        run_id="run_m1",
        step_id=1,
        agent="demand_pain",
        kind="llm_call",
        tokens_in=50,
        tokens_out=20,
        cost_usd=0.001,
        latency_ms=100,
        ts=datetime(2026, 12, 4, 12, 0, 0, tzinfo=UTC),
    )
    increment_step(rec, write_to_trace=True)
    after = AGENTOPS_STEPS_TOTAL.labels(
        run_id="run_m1", agent="demand_pain", kind="llm_call"
    )._value.get()
    assert after == before + 1.0


def test_verdict_counter() -> None:
    before = AGENTOPS_VERDICTS_TOTAL.labels(verdict="GO")._value.get()
    record_verdict("GO", 0.25)
    after = AGENTOPS_VERDICTS_TOTAL.labels(verdict="GO")._value.get()
    assert after == before + 1.0


def test_histogram_observes_latency() -> None:
    before_sum = AGENTOPS_VERDICT_LATENCY_SECONDS._sum.get()
    record_verdict("PIVOT", 0.42)
    after_sum = AGENTOPS_VERDICT_LATENCY_SECONDS._sum.get()
    assert after_sum >= before_sum + 0.42
