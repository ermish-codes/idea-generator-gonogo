"""Discover workflow: up to 3 rounds of Ideator -> Gap Analyst -> Skeptic -> Critic, then Validate survivors."""

from __future__ import annotations

import json
import os
import uuid
from typing import Any

import httpx
import structlog

from services.orchestrator.src.clients import ServiceClients, write_trace_step
from services.orchestrator.src.events import EventBus
from services.orchestrator.src.state_machine import RunContext, StepKind
from services.orchestrator.src.workflows.validate import run_validate

log = structlog.get_logger()

# M7 niche clustering and full M8 multi-agent debate can be plugged in later;
# this implements the core loop.


async def _ollama_json(prompt: str, system: str) -> dict[str, Any] | None:
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                f"{base_url}/api/chat",
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt},
                    ],
                    "format": "json",
                    "stream": False,
                    "options": {"temperature": 0.2, "num_predict": 384},
                },
            )
            resp.raise_for_status()
            content = str(resp.json()["message"]["content"]).strip()
            parsed = json.loads(content)
            return parsed if isinstance(parsed, dict) else None
    except (httpx.HTTPError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        log.warning("discover_llm_fallback", error=str(exc))
        return None


def _discover_limits() -> tuple[int, int, int]:
    max_ideas = max(1, int(os.getenv("DISCOVER_MAX_IDEAS", "5")))
    max_rounds = max(1, int(os.getenv("DISCOVER_MAX_ROUNDS", "3")))
    validate_top_n = max(1, int(os.getenv("DISCOVER_VALIDATE_TOP_N", "3")))
    return max_ideas, max_rounds, validate_top_n


def _fallback_ideas(niche: str, profile_skills: list[str], limit: int = 5) -> list[dict[str, Any]]:
    skill = profile_skills[0] if profile_skills else "python"
    templates = [
        {
            "id": str(uuid.uuid4()),
            "title": f"Offline {niche} Grader & Export Tool",
            "problem": f"Manual workflows and slow export in {niche}",
            "customer": f"{niche} practitioners",
            "gap_evidence_query": f"slow export {niche}",
        },
        {
            "id": str(uuid.uuid4()),
            "title": f"{niche} Local CLI Linter ({skill})",
            "problem": f"Missing deterministic checks for {niche} teams",
            "customer": f"{niche} engineers",
            "gap_evidence_query": f"missing {niche}",
        },
        {
            "id": str(uuid.uuid4()),
            "title": f"{niche} Privacy-First Workflow Sync",
            "problem": f"Cloud lock-in and GDPR worries in {niche}",
            "customer": f"{niche} leads",
            "gap_evidence_query": f"offline {niche}",
        },
        {
            "id": str(uuid.uuid4()),
            "title": f"{niche} Automated Digest & Reporting",
            "problem": f"Frustrating manual CSV reporting in {niche}",
            "customer": f"{niche} analysts",
            "gap_evidence_query": "slow export",
        },
        {
            "id": str(uuid.uuid4()),
            "title": f"{niche} Template & Checklist Runner",
            "problem": f"Repeated setup errors in {niche}",
            "customer": f"{niche} students",
            "gap_evidence_query": f"need {niche}",
        },
    ]
    return templates[:limit]


async def _propose_ideas(
    ctx: RunContext,
    llm_fn: Any = None,
    max_ideas: int = 5,
) -> list[dict[str, Any]]:
    niche = ctx.niche or (ctx.profile.interests[0] if ctx.profile.interests else "devtools")
    system = (
        'Return JSON ONLY: {"ideas": [{"title": str, "problem": str, '
        f'"customer": str, "gap_evidence_query": str}}]}} with exactly {max_ideas} ideas.'
    )
    user = (
        f"Niche: {niche}\n"
        f"Student skills: {ctx.profile.skills}\n"
        f"Goal: {ctx.profile.goal}\n"
        f"Propose {max_ideas} concise software project ideas fitting this student profile."
    )
    caller = llm_fn or _ollama_json
    parsed = await caller(user, system)
    if parsed and isinstance(parsed.get("ideas"), list) and parsed["ideas"]:
        ideas: list[dict[str, Any]] = []
        for raw in parsed["ideas"][:max_ideas]:
            if isinstance(raw, dict) and raw.get("title"):
                ideas.append(
                    {
                        "id": str(uuid.uuid4()),
                        "title": str(raw["title"]),
                        "problem": str(raw.get("problem", "")),
                        "customer": str(raw.get("customer", "")),
                        "gap_evidence_query": str(
                            raw.get("gap_evidence_query", raw["title"])
                        ),
                    }
                )
        if ideas:
            return ideas
    return _fallback_ideas(niche, ctx.profile.skills, limit=max_ideas)


async def _generate_objections(
    idea: dict[str, Any],
    llm_fn: Any = None,
) -> list[dict[str, Any]]:
    system = (
        'Return JSON ONLY: {"objections": [{"claim": str}]}. '
        "List 2 concise skeptical objections against this idea."
    )
    user = f"Idea: {idea['title']} — {idea['problem']}"
    caller = llm_fn or _ollama_json
    parsed = await caller(user, system)
    if parsed and isinstance(parsed.get("objections"), list) and parsed["objections"]:
        return [
            {"claim": str(o.get("claim", ""))}
            for o in parsed["objections"]
            if isinstance(o, dict) and o.get("claim")
        ]
    return [
        {"claim": f"{idea['title']} has existing competitors and slow adoption"},
    ]


async def run_discover(
    ctx: RunContext,
    clients: ServiceClients,
    bus: EventBus,
    db_session_factory: Any = None,
    *,
    llm_fn: Any = None,
) -> dict[str, Any]:
    """Execute the Discover workflow (up to 3 debate rounds + validate survivors)."""
    niche = ctx.niche or (ctx.profile.interests[0] if ctx.profile.interests else "devtools")
    ctx.niche = niche
    max_ideas, max_rounds, validate_top_n = _discover_limits()

    # STEP 1: IDEATOR
    ctx.current_step = StepKind.IDEATOR
    await bus.publish(ctx.run_id, {"type": "step_started", "step": "ideator", "agent": "ideator"})
    ideas = await _propose_ideas(ctx, llm_fn=llm_fn, max_ideas=max_ideas)
    evidence_by_idea: dict[str, list[dict[str, Any]]] = {}
    all_evidence: list[dict[str, Any]] = []

    for idea in ideas:
        res = await clients.search(idea["gap_evidence_query"], top_k=5)
        items = list(res.get("items", []))
        evidence_by_idea[idea["id"]] = items
        all_evidence.extend(items)
        idea["evidence_ids"] = [str(e["evidence_id"]) for e in items if e.get("evidence_id")]

    await write_trace_step(
        clients,
        ctx,
        agent="ideator",
        kind="llm_call",
        tool="propose_ideas",
        input_val={"niche": niche},
        output_val={"n_ideas": len(ideas)},
    )
    ctx.mark_step_done(StepKind.IDEATOR)

    survivors = list(ideas)
    rounds_run = 0
    for round_num in range(1, max_rounds + 1):
        rounds_run = round_num
        ctx.debate_round = round_num

        # GAP ANALYST
        ctx.current_step = StepKind.GAP_ANALYST
        for idea in survivors:
            gap_res = await clients.search(
                f"{idea['title']} missing features OR complaints", top_k=3
            )
            gap_items = list(gap_res.get("items", []))
            existing_ids = set(idea.get("evidence_ids", []))
            for item in gap_items:
                eid = str(item.get("evidence_id", ""))
                if eid and eid not in existing_ids:
                    evidence_by_idea[idea["id"]].append(item)
                    all_evidence.append(item)
                    existing_ids.add(eid)
            idea["evidence_ids"] = list(existing_ids)

        # SKEPTIC + CRITIC
        ctx.current_step = StepKind.SKEPTIC
        next_survivors: list[dict[str, Any]] = []
        for idea in survivors:
            objections = await _generate_objections(idea, llm_fn=llm_fn)
            ev_ids = list(idea.get("evidence_ids", []))
            claims_payload = [
                {"text": obj["claim"], "evidence_ids": ev_ids} for obj in objections
            ]
            ctx.current_step = StepKind.CRITIC
            chk = await clients.check_claims(claims_payload, all_evidence)
            verdicts = [r.get("verdict") for r in chk.get("results", [])]
            all_supported = bool(verdicts) and all(v == "SUPPORTED" for v in verdicts)
            if not all_supported:
                next_survivors.append(idea)

        if not next_survivors and survivors:
            next_survivors = survivors[:1]

        await bus.publish(
            ctx.run_id,
            {
                "type": "debate_round",
                "round": round_num,
                "n_ideas": len(survivors),
                "n_survived": len(next_survivors),
            },
        )
        await write_trace_step(
            clients,
            ctx,
            agent="critic",
            kind="decision",
            tool="debate_round",
            input_val={"round": round_num, "n_ideas": len(survivors)},
            output_val={"n_survived": len(next_survivors)},
        )
        survivors = next_survivors
        if len(survivors) <= 3:
            break

    # Validate up to top N survivors
    ranked: list[dict[str, Any]] = []
    for idea in survivors[:validate_top_n]:
        sub_ctx = RunContext(
            run_id=ctx.run_id,
            workflow=ctx.workflow,
            profile=ctx.profile,
            idea_text=f"{idea['title']}: {idea['problem']}",
            niche=niche,
            max_budget_usd=ctx.max_budget_usd,
        )
        sub_ctx.step_id_counter = ctx.step_id_counter
        # Skip intake for internal survivor validation (already derived from profile + niche)
        sub_ctx.mark_step_done(StepKind.INTAKE)
        sub_verdict = await run_validate(
            sub_ctx,
            clients,
            bus,
            db_session_factory,
            preloaded_evidence=evidence_by_idea.get(idea["id"], []),
            idea_id_override=idea["id"],
        )
        ctx.step_id_counter = sub_ctx.step_id_counter
        ctx.spent_usd = round(ctx.spent_usd + sub_ctx.spent_usd, 6)
        ctx.tokens_in += sub_ctx.tokens_in
        ctx.tokens_out += sub_ctx.tokens_out

        scored_entry = {
            "idea_id": idea["id"],
            "title": idea["title"],
            "verdict": sub_verdict.get("verdict"),
            "score": float(sub_verdict.get("score", 0.0)),
            "verdict_payload": sub_verdict,
        }
        ranked.append(scored_entry)
        await bus.publish(
            ctx.run_id,
            {
                "type": "idea_scored",
                "idea_id": idea["id"],
                "verdict": scored_entry["verdict"],
                "score": scored_entry["score"],
            },
        )

    ranked.sort(key=lambda item: float(item["score"]), reverse=True)
    result = {
        "niche": niche,
        "rounds": rounds_run,
        "survivors": ranked,
    }
    ctx.result = result
    return result
