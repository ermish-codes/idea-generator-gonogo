"""Unit tests for orchestrator state_machine."""

from __future__ import annotations

from schemas.profile import StudentProfile
from services.orchestrator.src.state_machine import (
    RunContext,
    RunState,
    StepKind,
    WorkflowKind,
)


def test_run_context_initial_state(sample_profile: StudentProfile) -> None:
    ctx = RunContext("run_1", WorkflowKind.VALIDATE, sample_profile, idea_text="Test")
    assert ctx.state == RunState.PENDING
    assert ctx.current_step is None
    assert ctx.steps_completed == []
    assert ctx.spent_usd == 0.0


def test_next_step_id_increments(sample_profile: StudentProfile) -> None:
    ctx = RunContext("run_2", WorkflowKind.VALIDATE, sample_profile)
    assert ctx.next_step_id() == 1
    assert ctx.next_step_id() == 2
    assert ctx.next_step_id() == 3


def test_state_transitions_valid(sample_profile: StudentProfile) -> None:
    ctx = RunContext("run_3", WorkflowKind.VALIDATE, sample_profile)
    ctx.state = RunState.RUNNING
    ctx.mark_step_done(StepKind.INTAKE)
    assert ctx.is_step_done(StepKind.INTAKE) is True
    assert ctx.is_step_done(StepKind.EVIDENCE) is False
    ctx.state = RunState.COMPLETED
    assert ctx.state == RunState.COMPLETED
