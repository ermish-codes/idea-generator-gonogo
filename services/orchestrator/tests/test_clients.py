"""Unit tests for ServiceClients retries, budget recording, and trace helpers."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from schemas.profile import StudentProfile
from services.orchestrator.src.clients import ServiceClients, write_trace_step
from services.orchestrator.src.state_machine import RunContext, WorkflowKind


@pytest.mark.asyncio
async def test_search_retries_on_503(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = 0

    async def _fake_post(
        self: httpx.AsyncClient, url: str, **_kwargs: Any
    ) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        req = httpx.Request("POST", url)
        if attempts == 1:
            return httpx.Response(status_code=503, request=req)
        return httpx.Response(status_code=200, request=req, json={"items": [], "scores": []})

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)
    clients = ServiceClients("http://kb", "http://sc", "http://ve", "http://cr", "http://ag")
    res = await clients.search("slow export")
    await clients.close()
    assert attempts == 2
    assert res == {"items": [], "scores": []}


@pytest.mark.asyncio
async def test_search_raises_after_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _always_503(
        self: httpx.AsyncClient, url: str, **_kwargs: Any
    ) -> httpx.Response:
        return httpx.Response(status_code=503, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", _always_503)
    clients = ServiceClients("http://kb", "http://sc", "http://ve", "http://cr", "http://ag")
    with pytest.raises(httpx.HTTPStatusError):
        await clients.search("slow export")
    await clients.close()


@pytest.mark.asyncio
async def test_write_trace_step_updates_ctx_counters(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    ctx = RunContext("run_tr", WorkflowKind.VALIDATE, sample_profile)
    await write_trace_step(
        fake_clients,
        ctx,
        agent="intake",
        kind="decision",
        tool="rail",
        input_val="idea",
        output_val="ok",
        tokens_in=120,
        tokens_out=30,
        cost_usd=0.005,
        latency_ms=42,
    )
    assert ctx.tokens_in == 120
    assert ctx.tokens_out == 30
    assert ctx.spent_usd == pytest.approx(0.005)
    assert len(fake_clients.traces) == 1
    assert fake_clients.traces[0]["step_id"] == 1


@pytest.mark.asyncio
async def test_budget_record_integration(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    ctx = RunContext("run_br", WorkflowKind.VALIDATE, sample_profile)
    await write_trace_step(
        fake_clients,
        ctx,
        agent="scorer",
        kind="llm_call",
        tool="score",
        input_val={},
        output_val={},
        tokens_in=50,
        tokens_out=10,
        cost_usd=0.01,
    )
    budget_calls = [c for c in fake_clients.calls if c[0] == "budget_record"]
    assert len(budget_calls) == 1
    assert budget_calls[0][1]["cost_usd"] == 0.01
