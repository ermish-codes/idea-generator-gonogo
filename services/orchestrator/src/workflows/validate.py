"""Validate workflow: 8-step idempotent state machine."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

import structlog
from sqlalchemy.exc import SQLAlchemyError

from services.orchestrator.src.clients import ServiceClients, write_trace_step
from services.orchestrator.src.errors import BudgetExceeded, WorkflowError
from services.orchestrator.src.events import EventBus
from services.orchestrator.src.state_machine import RunContext, StepKind
from services.validators.src.feature_extraction import estimate_effort_hours

log = structlog.get_logger()

_DIMENSIONS: tuple[str, ...] = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
_BLOCKER_RE = re.compile(r"(?i)\b(gdpr|legal|harm|violation|liability)\b")


async def _check_budget(clients: ServiceClients, ctx: RunContext) -> None:
    chk = await clients.budget_check(ctx.run_id)
    if not chk.get("ok", True):
        exceeded = chk.get("exceeded", ["budget"])
        raise BudgetExceeded(f"budget exceeded: {exceeded}")


def _normalize_six_scores(
    raw_scores: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_dim = {str(item["dimension"]): dict(item) for item in raw_scores}
    normalized: list[dict[str, Any]] = []
    for dim in _DIMENSIONS:
        if dim in by_dim:
            normalized.append(by_dim[dim])
        else:
            normalized.append(
                {
                    "dimension": dim,
                    "score": 0.0,
                    "confidence": 0.0,
                    "evidence_ids": ["abstain"],
                    "features": {},
                    "reason": "Scorer abstained for this dimension.",
                    "rubric_version": "r5",
                    "model": "abstain",
                }
            )
    return normalized


async def _persist_verdict_to_db(
    db_session_factory: Any,
    idea_id: str,
    idea_text: str,
    verdict_data: dict[str, Any],
    ctx: RunContext,
) -> bool:
    if db_session_factory is None:
        return True
    try:
        from services.gateway.src.db.models import (
            DimensionScoreRecord,
            Idea,
            IdeaVersion,
            TraceIndex,
            User,
            VerdictRecord,
        )

        async with db_session_factory() as session:
            uid = uuid.uuid4()
            try:
                uid = uuid.UUID(ctx.profile.user_id)
            except ValueError:
                pass
            existing_user = await session.get(User, uid)
            if existing_user is None:
                session.add(
                    User(id=uid, email=f"{uid}@local.dev", hash="orchestrator-auto")
                )
                await session.flush()

            try:
                idea_uuid = uuid.UUID(idea_id)
            except ValueError:
                idea_uuid = uuid.uuid4()
            idea_row = Idea(
                id=idea_uuid,
                user_id=uid,
                title=idea_text[:80],
                source="own" if ctx.workflow.value == "validate" else "generated",
            )
            session.add(idea_row)
            await session.flush()

            ver_uuid = uuid.uuid4()
            ver_row = IdeaVersion(
                id=ver_uuid,
                idea_id=idea_uuid,
                version=int(verdict_data.get("version", 1)),
                text=idea_text,
            )
            session.add(ver_row)
            await session.flush()

            v_uuid = uuid.uuid4()
            v_row = VerdictRecord(
                id=v_uuid,
                version_id=ver_uuid,
                run_id=ctx.run_id,
                verdict=str(verdict_data["verdict"]),
                stability=str(verdict_data["stability"]),
                score=float(verdict_data["score"]),
                confidence=float(verdict_data["confidence"]),
                payload=verdict_data,
            )
            session.add(v_row)
            await session.flush()

            for s in verdict_data.get("scores", []):
                session.add(
                    DimensionScoreRecord(
                        id=uuid.uuid4(),
                        verdict_id=v_uuid,
                        dimension=str(s["dimension"]),
                        score=float(s["score"]),
                        conf=float(s["confidence"]),
                        evidence_ids=list(s["evidence_ids"]),
                        rubric_version=str(s.get("rubric_version", "r5")),
                        model=str(s.get("model", "unknown")),
                        reason=str(s.get("reason", "")),
                    )
                )

            trace_idx = await session.get(TraceIndex, ctx.run_id)
            if trace_idx is None:
                session.add(
                    TraceIndex(
                        run_id=ctx.run_id,
                        cost=ctx.spent_usd,
                        latency_ms=0,
                        status="done",
                    )
                )
            else:
                trace_idx.cost = ctx.spent_usd
                trace_idx.status = "done"

            await session.commit()
        return True
    except (SQLAlchemyError, OSError, RuntimeError, ValueError) as exc:
        log.warning("db_persist_failed", run_id=ctx.run_id, idea_id=idea_id, error=str(exc))
        return False


async def run_validate(
    ctx: RunContext,
    clients: ServiceClients,
    bus: EventBus,
    db_session_factory: Any = None,
    *,
    preloaded_evidence: list[dict[str, Any]] | None = None,
    idea_id_override: str | None = None,
) -> dict[str, Any]:
    """Execute the 8-step Validate workflow with idempotent step tracking."""
    idea_text = ctx.idea_text or ""
    idea_id = idea_id_override or str(uuid.uuid4())
    profile_dict = ctx.profile.model_dump(mode="json")

    evidence_pool: list[dict[str, Any]] = list(preloaded_evidence or [])
    scores_list: list[dict[str, Any]] = []
    data_quality = "high"
    gates_dict: dict[str, Any] = {}
    verdict_data: dict[str, Any] = {}

    # STEP 1: INTAKE
    if not ctx.is_step_done(StepKind.INTAKE):
        ctx.current_step = StepKind.INTAKE
        await bus.publish(ctx.run_id, {"type": "step_started", "step": "intake", "agent": "intake"})
        t0 = time.perf_counter()

        rail_res = await clients.rail(idea_text, kind="idea")
        if not rail_res.get("ok", False):
            raise WorkflowError(f"input rejected: {rail_res.get('reason', 'invalid input')}")

        prof_res = await clients.rail_profile(profile_dict)
        if not prof_res.get("ok", False):
            raise WorkflowError(f"profile rejected: {prof_res.get('reason', 'invalid profile')}")

        dur = int((time.perf_counter() - t0) * 1000)
        await bus.publish(ctx.run_id, {"type": "step_completed", "step": "intake", "duration_ms": dur})
        await write_trace_step(
            clients,
            ctx,
            agent="intake",
            kind="decision",
            tool="rail",
            input_val=idea_text[:200],
            output_val=rail_res.get("reason") or "ok",
            latency_ms=dur,
        )
        await _check_budget(clients, ctx)
        ctx.mark_step_done(StepKind.INTAKE)

    # STEP 2: EVIDENCE
    if not ctx.is_step_done(StepKind.EVIDENCE):
        ctx.current_step = StepKind.EVIDENCE
        await bus.publish(ctx.run_id, {"type": "step_started", "step": "evidence", "agent": "evidence_retriever"})
        await _check_budget(clients, ctx)
        t0 = time.perf_counter()

        if preloaded_evidence is None:
            search_res = await clients.search(idea_text, top_k=10)
            evidence_pool = list(search_res.get("items", []))

        dur = int((time.perf_counter() - t0) * 1000)
        await bus.publish(
            ctx.run_id,
            {
                "type": "step_completed",
                "step": "evidence",
                "duration_ms": dur,
                "evidence_count": len(evidence_pool),
            },
        )
        await write_trace_step(
            clients,
            ctx,
            agent="evidence_retriever",
            kind="tool_call",
            tool="search_kb",
            input_val={"query": idea_text[:100]},
            output_val={"n_items": len(evidence_pool)},
            latency_ms=dur,
        )
        ctx.mark_step_done(StepKind.EVIDENCE)

    # STEP 3: SCORERS
    if not ctx.is_step_done(StepKind.SCORERS):
        ctx.current_step = StepKind.SCORERS
        await bus.publish(ctx.run_id, {"type": "step_started", "step": "scorers", "agent": "scorer_aggregator"})
        await _check_budget(clients, ctx)
        t0 = time.perf_counter()

        score_res = await clients.score(idea_text, profile_dict, evidence_pool)
        raw_scores = list(score_res.get("scores", []))
        complete = bool(score_res.get("complete", len(raw_scores) == 6))
        if not complete:
            data_quality = "low"
        scores_list = _normalize_six_scores(raw_scores)

        dur = int((time.perf_counter() - t0) * 1000)
        est_tokens_in = len(evidence_pool) * 120 + 200
        est_tokens_out = len(raw_scores) * 60
        await bus.publish(
            ctx.run_id,
            {
                "type": "step_completed",
                "step": "scorers",
                "duration_ms": dur,
                "n_scores": len(raw_scores),
                "complete": complete,
            },
        )
        await write_trace_step(
            clients,
            ctx,
            agent="scorer_aggregator",
            kind="llm_call",
            tool="score",
            input_val={"n_evidence": len(evidence_pool)},
            output_val={"n_scores": len(raw_scores), "complete": complete},
            tokens_in=est_tokens_in,
            tokens_out=est_tokens_out,
            latency_ms=dur,
        )
        ctx.mark_step_done(StepKind.SCORERS)

    # STEP 4: FEATURES
    if not ctx.is_step_done(StepKind.FEATURES):
        ctx.current_step = StepKind.FEATURES
        await bus.publish(ctx.run_id, {"type": "step_started", "step": "features", "agent": "feature_extractor"})
        t0 = time.perf_counter()

        n_sources = len({str(e.get("card_id", "")) for e in evidence_pool if e.get("card_id")})
        n_platforms = len({str(e.get("source", "")) for e in evidence_pool if e.get("source")})
        est_hours = estimate_effort_hours(ctx.profile)
        avail_hours = float(
            ctx.profile.hours_per_week * ctx.profile.weeks_available * ctx.profile.team_size
        )
        score_map = {str(s["dimension"]): float(s["score"]) for s in scores_list}
        has_blocker = any(
            bool(_BLOCKER_RE.search(str(e.get("quote", "")))) for e in evidence_pool
        ) and score_map.get("risk", 5.0) < 2.0
        has_clone = score_map.get("competition", 5.0) < 2.0
        diff_score = score_map.get("differentiation", 3.0)

        gates_dict = {
            "n_independent_sources": n_sources,
            "n_platforms": n_platforms,
            "estimated_effort_hours": est_hours,
            "available_hours": avail_hours,
            "has_legal_or_safety_blocker": has_blocker,
            "blocker_name": "legal/safety risk" if has_blocker else None,
            "has_same_user_clone": has_clone,
            "clone_product_name": "existing incumbent" if has_clone else None,
            "differentiation_score": diff_score,
        }

        dur = int((time.perf_counter() - t0) * 1000)
        await bus.publish(ctx.run_id, {"type": "step_completed", "step": "features", "duration_ms": dur})
        await write_trace_step(
            clients,
            ctx,
            agent="feature_extractor",
            kind="decision",
            tool="features",
            input_val={"n_evidence": len(evidence_pool)},
            output_val=gates_dict,
            latency_ms=dur,
        )
        ctx.mark_step_done(StepKind.FEATURES)

    # STEP 5: VERDICT
    if not ctx.is_step_done(StepKind.VERDICT):
        ctx.current_step = StepKind.VERDICT
        await bus.publish(ctx.run_id, {"type": "step_started", "step": "verdict", "agent": "verdict_engine"})
        await _check_budget(clients, ctx)
        t0 = time.perf_counter()

        verdict_payload: dict[str, Any] = {
            "idea_id": idea_id,
            "version": 1,
            "run_id": ctx.run_id,
            "profile": profile_dict,
            "dimension_scores": scores_list,
            "gates": gates_dict,
        }
        verdict_data = await clients.verdict(verdict_payload)
        dur = int((time.perf_counter() - t0) * 1000)

        await bus.publish(
            ctx.run_id,
            {
                "type": "verdict_ready",
                "verdict": verdict_data.get("verdict"),
                "score": verdict_data.get("score"),
                "stability": verdict_data.get("stability"),
                "idea_id": idea_id,
                "version": verdict_data.get("version", 1),
            },
        )
        await write_trace_step(
            clients,
            ctx,
            agent="verdict_engine",
            kind="decision",
            tool="verdict",
            input_val={"idea_id": idea_id},
            output_val={
                "verdict": verdict_data.get("verdict"),
                "score": verdict_data.get("score"),
            },
            latency_ms=dur,
        )
        ctx.mark_step_done(StepKind.VERDICT)

    # STEP 6: CHALLENGE
    if not ctx.is_step_done(StepKind.CHALLENGE):
        ctx.current_step = StepKind.CHALLENGE
        await bus.publish(ctx.run_id, {"type": "step_started", "step": "challenge", "agent": "challenger"})
        t0 = time.perf_counter()
        challenge_outcome = "skipped"

        if (
            verdict_data.get("verdict") in ("NO-GO", "PIVOT")
            or verdict_data.get("stability") == "BORDERLINE"
        ) and evidence_pool:
            weakest = str(verdict_data.get("weakest_dimension") or "competition")
            claim_text = f"The score of {weakest} is accurate"
            all_ids = [str(e["evidence_id"]) for e in evidence_pool if e.get("evidence_id")]
            if all_ids:
                chk_res = await clients.check_claims(
                    [{"text": claim_text, "evidence_ids": all_ids}],
                    evidence_pool,
                )
                results = chk_res.get("results", [])
                if results and results[0].get("verdict") == "UNSUPPORTED":
                    for item in scores_list:
                        if item["dimension"] == weakest:
                            item["score"] = max(0.0, round(float(item["score"]) - 0.5, 2))
                    verdict_data = await clients.verdict(
                        {
                            "idea_id": idea_id,
                            "version": int(verdict_data.get("version", 1)) + 1,
                            "run_id": ctx.run_id,
                            "profile": profile_dict,
                            "dimension_scores": scores_list,
                            "gates": gates_dict,
                        }
                    )
                    challenge_outcome = "penalty_applied"
                else:
                    challenge_outcome = "defended"

        dur = int((time.perf_counter() - t0) * 1000)
        await bus.publish(
            ctx.run_id,
            {"type": "step_completed", "step": "challenge", "duration_ms": dur, "outcome": challenge_outcome},
        )
        await write_trace_step(
            clients,
            ctx,
            agent="challenger",
            kind="decision",
            tool="check_claims",
            input_val={"verdict": verdict_data.get("verdict")},
            output_val=challenge_outcome,
            latency_ms=dur,
        )
        ctx.mark_step_done(StepKind.CHALLENGE)

    # STEP 7: STABILITY
    if not ctx.is_step_done(StepKind.STABILITY):
        ctx.current_step = StepKind.STABILITY
        await bus.publish(ctx.run_id, {"type": "step_started", "step": "stability", "agent": "stability_check"})
        stability = verdict_data.get("stability", "STABLE")
        await bus.publish(
            ctx.run_id,
            {"type": "step_completed", "step": "stability", "duration_ms": 0, "stability": stability},
        )
        await write_trace_step(
            clients,
            ctx,
            agent="stability_check",
            kind="decision",
            tool="sensitivity",
            input_val={"idea_id": idea_id},
            output_val=stability,
        )
        ctx.mark_step_done(StepKind.STABILITY)

    # STEP 8: CARD
    if not ctx.is_step_done(StepKind.CARD):
        ctx.current_step = StepKind.CARD
        await bus.publish(ctx.run_id, {"type": "step_started", "step": "card", "agent": "persist"})
        t0 = time.perf_counter()

        persisted = await _persist_verdict_to_db(
            db_session_factory, idea_id, idea_text, verdict_data, ctx
        )
        if not persisted:
            verdict_data["persistence_failed"] = True

        dur = int((time.perf_counter() - t0) * 1000)
        await bus.publish(ctx.run_id, {"type": "step_completed", "step": "card", "duration_ms": dur})
        await write_trace_step(
            clients,
            ctx,
            agent="persist",
            kind="decision",
            tool="db",
            input_val={"idea_id": idea_id},
            output_val="saved" if persisted else "persistence_failed",
            latency_ms=dur,
        )
        ctx.mark_step_done(StepKind.CARD)

    result: dict[str, Any] = {
        **verdict_data,
        "idea_id": idea_id,
        "version": verdict_data.get("version", 1),
        "data_quality": data_quality,
    }
    ctx.result = result
    return result
