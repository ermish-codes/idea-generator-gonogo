"""Async background run manager and human-in-the-loop approval helper."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import structlog

from schemas.profile import StudentProfile
from services.orchestrator.src.clients import ServiceClients
from services.orchestrator.src.errors import BudgetExceeded, UserDeclined
from services.orchestrator.src.events import EventBus
from services.orchestrator.src.state_machine import (
    RunContext,
    RunState,
    WorkflowKind,
)
from services.orchestrator.src.workflows.discover import run_discover
from services.orchestrator.src.workflows.validate import run_validate

log = structlog.get_logger()


class RunManager:
    """Manages async workflow execution, state tracking, and approvals."""

    def __init__(
        self,
        clients: ServiceClients,
        bus: EventBus,
        db_session_factory: Any = None,
        redis_url: str | None = None,
    ) -> None:
        self.runs: dict[str, RunContext] = {}
        self.tasks: dict[str, asyncio.Task[None]] = {}
        self.clients = clients
        self.bus = bus
        self.db_factory = db_session_factory
        self.redis_url = redis_url
        self.lock = asyncio.Lock()

    async def start_run(
        self,
        workflow: WorkflowKind,
        profile: StudentProfile,
        idea_text: str | None = None,
        niche: str | None = None,
    ) -> str:
        """Create a RunContext, register it, and launch background execution."""
        run_id = f"run_{uuid.uuid4().hex[:12]}"
        ctx = RunContext(
            run_id=run_id,
            workflow=workflow,
            profile=profile,
            idea_text=idea_text,
            niche=niche,
        )
        async with self.lock:
            self.runs[run_id] = ctx
        await self.clients.budget_start(run_id)
        task = asyncio.create_task(self._execute(ctx))
        self.tasks[run_id] = task
        return run_id

    async def _execute(self, ctx: RunContext) -> None:
        try:
            ctx.state = RunState.RUNNING
            await self.bus.publish(
                ctx.run_id,
                {
                    "type": "run_started",
                    "workflow": ctx.workflow.value,
                    "profile": ctx.profile.model_dump(mode="json"),
                },
            )
            if ctx.workflow == WorkflowKind.VALIDATE:
                ctx.result = await run_validate(
                    ctx, self.clients, self.bus, self.db_factory
                )
            else:
                ctx.result = await run_discover(
                    ctx, self.clients, self.bus, self.db_factory
                )
            ctx.state = RunState.COMPLETED
            await self.bus.publish(
                ctx.run_id,
                {
                    "type": "run_completed",
                    "result": ctx.result,
                    "spent_usd": ctx.spent_usd,
                    "tokens_in": ctx.tokens_in,
                    "tokens_out": ctx.tokens_out,
                },
            )
        except Exception as exc:
            log.exception("run_failed", run_id=ctx.run_id)
            ctx.state = RunState.FAILED
            ctx.error = str(exc)
            await self.bus.publish(
                ctx.run_id,
                {
                    "type": "error",
                    "step": ctx.current_step.value if ctx.current_step else None,
                    "message": str(exc),
                },
            )

    async def get(self, run_id: str) -> RunContext | None:
        """Return RunContext for run_id if present."""
        return self.runs.get(run_id)

    async def approve(self, run_id: str, action: str, decision: str) -> bool:
        """Resolve a pending human approval for run_id."""
        ctx = self.runs.get(run_id)
        if not ctx or not ctx.pending_approval:
            return False
        if ctx.pending_approval.get("action") != action:
            return False
        ctx.last_approval_decision = decision
        ctx.pending_approval = None
        if ctx.state == RunState.WAITING_APPROVAL:
            ctx.state = RunState.RUNNING
        await self.bus.publish(
            run_id,
            {"type": "approval_resolved", "action": action, "decision": decision},
        )
        return True

    async def answer(self, run_id: str, question_id: str, answer: str) -> bool:
        """Store a user answer for a waiting run."""
        ctx = self.runs.get(run_id)
        if not ctx:
            return False
        ctx.pending_answers[question_id] = answer
        if ctx.state == RunState.WAITING_ANSWER:
            ctx.state = RunState.RUNNING
        return True


async def require_approval(
    ctx: RunContext,
    clients: ServiceClients,
    bus: EventBus,
    action: str,
    cost_usd: float,
    run_budget_remaining_usd: float,
    *,
    poll_interval: float = 1.0,
    max_polls: int = 300,
) -> bool:
    """Check M12 approval gate and block until user approves/declines if needed."""
    check = await clients.approve_check(action, run_budget_remaining_usd, ctx.spent_usd)
    if check.get("hard_reject"):
        raise BudgetExceeded(f"hard reject: {check.get('reason')}")
    if not check.get("needs_approval"):
        return True

    ctx.state = RunState.WAITING_APPROVAL
    ctx.last_approval_decision = None
    ctx.pending_approval = {
        "action": action,
        "cost_usd": cost_usd,
        "reason": check.get("reason"),
    }
    await bus.publish(
        ctx.run_id,
        {
            "type": "approval_required",
            "action": action,
            "cost_usd": cost_usd,
            "reason": check.get("reason"),
        },
    )

    for _ in range(max_polls):
        await asyncio.sleep(poll_interval)
        if ctx.pending_approval is None:
            if ctx.last_approval_decision != "approved":
                raise UserDeclined(f"user declined {action}")
            return True

    raise TimeoutError("approval timeout")
