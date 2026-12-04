"""Unit tests for RunManager lifecycle and human-in-the-loop approvals."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from schemas.profile import StudentProfile
from services.orchestrator.src.events import EventBus
from services.orchestrator.src.runner import RunManager, require_approval
from services.orchestrator.src.state_machine import RunContext, RunState, WorkflowKind


@pytest.mark.asyncio
async def test_start_run_returns_id(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    mgr = RunManager(fake_clients, EventBus())
    run_id = await mgr.start_run(WorkflowKind.VALIDATE, sample_profile, idea_text="Offline grader")
    assert run_id.startswith("run_")
    await mgr.tasks[run_id]


@pytest.mark.asyncio
async def test_get_run_after_start(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    mgr = RunManager(fake_clients, EventBus())
    run_id = await mgr.start_run(WorkflowKind.VALIDATE, sample_profile, idea_text="Offline grader")
    await mgr.tasks[run_id]
    ctx = await mgr.get(run_id)
    assert ctx is not None
    assert ctx.state == RunState.COMPLETED
    assert ctx.result is not None


@pytest.mark.asyncio
async def test_approve_resolves_pending(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    fake_clients.approve_needs = True
    bus = EventBus()
    mgr = RunManager(fake_clients, bus)
    ctx = RunContext("run_app", WorkflowKind.VALIDATE, sample_profile)
    mgr.runs["run_app"] = ctx

    async def _approve_soon() -> None:
        await asyncio.sleep(0.05)
        ok = await mgr.approve("run_app", "deep_search", "approved")
        assert ok is True

    task = asyncio.create_task(_approve_soon())
    approved = await require_approval(
        ctx,
        fake_clients,
        bus,
        "deep_search",
        0.05,
        0.50,
        poll_interval=0.02,
        max_polls=20,
    )
    await task
    assert approved is True
    assert ctx.state == RunState.RUNNING


@pytest.mark.asyncio
async def test_failed_run_sets_error_state(
    fake_clients: Any, sample_profile: StudentProfile
) -> None:
    fake_clients.rail_ok = False
    fake_clients.rail_reason = "empty"
    mgr = RunManager(fake_clients, EventBus())
    run_id = await mgr.start_run(WorkflowKind.VALIDATE, sample_profile, idea_text="   ")
    await mgr.tasks[run_id]
    ctx = await mgr.get(run_id)
    assert ctx is not None
    assert ctx.state == RunState.FAILED
    assert ctx.error is not None and "input rejected" in ctx.error
