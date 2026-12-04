"""State machine definitions and RunContext for Validate and Discover workflows."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.profile import StudentProfile


class RunState(str, Enum):
    """Lifecycle states for an orchestrator run."""

    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    WAITING_ANSWER = "waiting_answer"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WorkflowKind(str, Enum):
    """Supported orchestrator workflow types."""

    VALIDATE = "validate"
    DISCOVER = "discover"


class StepKind(str, Enum):
    """Named steps across Validate and Discover workflows."""

    INTAKE = "intake"
    EVIDENCE = "evidence"
    SCORERS = "scorers"
    FEATURES = "features"
    VERDICT = "verdict"
    CHALLENGE = "challenge"
    STABILITY = "stability"
    CARD = "card"
    IDEATOR = "ideator"
    GAP_ANALYST = "gap_analyst"
    SKEPTIC = "skeptic"
    CRITIC = "critic"


VALIDATE_STEPS: list[StepKind] = [
    StepKind.INTAKE,
    StepKind.EVIDENCE,
    StepKind.SCORERS,
    StepKind.FEATURES,
    StepKind.VERDICT,
    StepKind.CHALLENGE,
    StepKind.STABILITY,
    StepKind.CARD,
]

DISCOVER_STEPS: list[StepKind] = [
    StepKind.IDEATOR,
    StepKind.GAP_ANALYST,
    StepKind.SKEPTIC,
    StepKind.CRITIC,
]


class RunContext:
    """Mutable state container for a single workflow execution."""

    def __init__(
        self,
        run_id: str,
        workflow: WorkflowKind,
        profile: StudentProfile,
        idea_text: str | None = None,
        niche: str | None = None,
        max_budget_usd: float = 2.0,
    ) -> None:
        self.run_id = run_id
        self.workflow = workflow
        self.profile = profile
        self.idea_text = idea_text
        self.niche = niche
        self.max_budget_usd = max_budget_usd
        self.state: RunState = RunState.PENDING
        self.current_step: StepKind | None = None
        self.steps_completed: list[str] = []
        self.result: dict[str, Any] | None = None
        self.error: str | None = None
        self.spent_usd: float = 0.0
        self.tokens_in: int = 0
        self.tokens_out: int = 0
        self.step_id_counter: int = 0
        self.pending_approval: dict[str, Any] | None = None
        self.last_approval_decision: str | None = None
        self.pending_answers: dict[str, str] = {}
        self.debate_round: int = 0
        self.created_at: str = datetime.now(UTC).isoformat()

    def next_step_id(self) -> int:
        """Return monotonically increasing step_id for TraceRecords."""
        self.step_id_counter += 1
        return self.step_id_counter

    def is_step_done(self, step: StepKind) -> bool:
        """Check whether step was already completed (for idempotent resume)."""
        return step.value in self.steps_completed

    def mark_step_done(self, step: StepKind) -> None:
        """Record step completion if not already recorded."""
        if step.value not in self.steps_completed:
            self.steps_completed.append(step.value)
