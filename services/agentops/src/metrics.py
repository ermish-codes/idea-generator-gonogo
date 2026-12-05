"""Prometheus metrics and trace-coupled metric helpers for AgenticOps."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.trace import TraceRecord
from services._shared.metrics import safe_counter, safe_histogram
from services.agentops.src.trace_writer import write_trace

AGENTOPS_STEPS_TOTAL = safe_counter(
    "agentops_steps_total",
    "Total agent steps executed",
    ["run_id", "agent", "kind"],
)
AGENTOPS_TOKENS_IN_TOTAL = safe_counter(
    "agentops_tokens_in_total",
    "Total input tokens consumed",
    ["run_id"],
)
AGENTOPS_TOKENS_OUT_TOTAL = safe_counter(
    "agentops_tokens_out_total",
    "Total output tokens generated",
    ["run_id"],
)
AGENTOPS_COST_USD_TOTAL = safe_counter(
    "agentops_cost_usd_total",
    "Total USD cost incurred",
    ["run_id"],
)
AGENTOPS_CACHE_HITS_TOTAL = safe_counter(
    "agentops_cache_hits_total",
    "Total cache hits",
    ["cache_type"],
)
AGENTOPS_CACHE_MISSES_TOTAL = safe_counter(
    "agentops_cache_misses_total",
    "Total cache misses",
    ["cache_type"],
)
AGENTOPS_FALLBACKS_TOTAL = safe_counter(
    "agentops_fallbacks_total",
    "Total fallback invocations",
    ["service"],
)
AGENTOPS_APPROVALS_REQUESTED_TOTAL = safe_counter(
    "agentops_approvals_requested_total",
    "Total human approvals requested",
)
AGENTOPS_APPROVALS_GRANTED_TOTAL = safe_counter(
    "agentops_approvals_granted_total",
    "Total human approvals granted",
)
AGENTOPS_APPROVALS_DENIED_TOTAL = safe_counter(
    "agentops_approvals_denied_total",
    "Total human approvals denied",
)
AGENTOPS_INJECTIONS_BLOCKED_TOTAL = safe_counter(
    "agentops_injections_blocked_total",
    "Total prompt injections blocked",
)
AGENTOPS_VERDICTS_TOTAL = safe_counter(
    "agentops_verdicts_total",
    "Total verdicts emitted",
    ["verdict"],
)
AGENTOPS_VERDICT_LATENCY_SECONDS = safe_histogram(
    "agentops_verdict_latency_seconds",
    "Verdict pipeline latency in seconds",
)


def increment_step(record: TraceRecord, write_to_trace: bool = True) -> None:
    """Increment step, token, and cost counters and optionally append trace."""
    AGENTOPS_STEPS_TOTAL.labels(
        run_id=record.run_id, agent=record.agent, kind=record.kind
    ).inc()
    if record.tokens_in > 0:
        AGENTOPS_TOKENS_IN_TOTAL.labels(run_id=record.run_id).inc(record.tokens_in)
    if record.tokens_out > 0:
        AGENTOPS_TOKENS_OUT_TOTAL.labels(run_id=record.run_id).inc(record.tokens_out)
    if record.cost_usd > 0:
        AGENTOPS_COST_USD_TOTAL.labels(run_id=record.run_id).inc(record.cost_usd)
    if write_to_trace:
        write_trace(record)


def record_verdict(verdict_label: str, latency_seconds: float, trace: TraceRecord | None = None) -> None:
    """Increment verdict counter and observe latency histogram."""
    AGENTOPS_VERDICTS_TOTAL.labels(verdict=verdict_label).inc()
    AGENTOPS_VERDICT_LATENCY_SECONDS.observe(latency_seconds)
    if trace is not None:
        write_trace(trace)


def record_cache_hit(cache_type: str) -> None:
    AGENTOPS_CACHE_HITS_TOTAL.labels(cache_type=cache_type).inc()


def record_cache_miss(cache_type: str) -> None:
    AGENTOPS_CACHE_MISSES_TOTAL.labels(cache_type=cache_type).inc()


def record_fallback(service: str) -> None:
    AGENTOPS_FALLBACKS_TOTAL.labels(service=service).inc()


def record_approval(granted: bool | None = None) -> None:
    AGENTOPS_APPROVALS_REQUESTED_TOTAL.inc()
    if granted is True:
        AGENTOPS_APPROVALS_GRANTED_TOTAL.inc()
    elif granted is False:
        AGENTOPS_APPROVALS_DENIED_TOTAL.inc()


def record_injection_blocked() -> None:
    AGENTOPS_INJECTIONS_BLOCKED_TOTAL.inc()
