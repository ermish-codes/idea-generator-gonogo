"""Idea history, challenge, what-if, and comparison routes."""

from __future__ import annotations

import os
import uuid
from datetime import date
from typing import Annotated, Any

import httpx

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile
from schemas.verdict import Verdict
from services.gateway.src.auth.security import require_user
from services.gateway.src.cache.redis_client import KEY_PREFIX, get_redis
from services.gateway.src.clients.orchestrator_client import OrchestratorClient
from services.gateway.src.db.models import (
    DimensionScoreRecord,
    Idea,
    IdeaVersion,
    Profile,
    VerdictRecord,
)
from services.gateway.src.db.session import get_session

router = APIRouter(tags=["ideas"])


def _get_orchestrator(request: Request) -> OrchestratorClient:
    orch = getattr(request.app.state, "orchestrator", None)
    if isinstance(orch, OrchestratorClient):
        return orch
    url = os.getenv("ORCHESTRATOR_URL", "http://localhost:8003")
    orch = OrchestratorClient(url)
    request.app.state.orchestrator = orch
    return orch


async def _get_owned_idea(
    idea_id: str,
    user_id: str,
    session: AsyncSession,
) -> Idea:
    try:
        idea_uuid = uuid.UUID(idea_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Idea not found"
        ) from exc

    res = await session.execute(select(Idea).where(Idea.id == idea_uuid))
    idea = res.scalar_one_or_none()
    if idea is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Idea not found"
        )
    if str(idea.user_id) != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: idea belongs to another user",
        )
    return idea


async def _invalidate_verdict_cache(idea_id: str) -> None:
    redis = get_redis()
    pattern = f"{KEY_PREFIX}verdict:{idea_id}:pv*:rv*:wv*"
    keys = [key async for key in redis.scan_iter(match=pattern)]
    if keys:
        await redis.delete(*keys)


class ChallengeBody(BaseModel):
    """Request body for POST /ideas/{idea_id}/challenge."""

    claim_text: str
    evidence_ids: list[str] | None = None
    evidence_pool: list[EvidenceItem] | None = None


class WhatIfBody(BaseModel):
    """Request body for POST /ideas/{idea_id}/whatif."""

    original_verdict: Verdict | None = None
    change: dict[str, Any] | None = None
    profile: StudentProfile | None = None
    dimension: str | None = None
    new_score: float | None = None


@router.post("/ideas/{idea_id}/challenge")
async def challenge_idea(
    idea_id: str,
    body: ChallengeBody,
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Proxy claim challenge to M3 -> M12 /check, loading DB evidence if omitted."""
    ev_ids = list(body.evidence_ids) if body.evidence_ids is not None else []
    ev_pool = (
        [e.model_dump(mode="json") for e in body.evidence_pool]
        if body.evidence_pool is not None
        else []
    )

    if body.evidence_ids is None or body.evidence_pool is None:
        idea = await _get_owned_idea(idea_id, user_id, session)
        ver_res = await session.execute(
            select(VerdictRecord)
            .join(IdeaVersion, VerdictRecord.version_id == IdeaVersion.id)
            .where(IdeaVersion.idea_id == idea.id)
            .order_by(IdeaVersion.version.desc())
            .limit(1)
        )
        latest_verdict = ver_res.scalar_one_or_none()
        if latest_verdict is not None:
            dim_res = await session.execute(
                select(DimensionScoreRecord).where(
                    DimensionScoreRecord.verdict_id == latest_verdict.id
                )
            )
            reasons_by_eid: dict[str, str] = {}
            seen_ids: set[str] = set()
            for ds in dim_res.scalars().all():
                for eid in ds.evidence_ids:
                    if eid and eid != "abstain" and eid not in seen_ids:
                        seen_ids.add(eid)
                        reasons_by_eid[eid] = ds.reason or idea.title
                        if body.evidence_ids is None:
                            ev_ids.append(eid)

            for raw_score in latest_verdict.payload.get("scores", []):
                if not isinstance(raw_score, dict):
                    continue
                for eid in raw_score.get("evidence_ids", []):
                    if isinstance(eid, str) and eid and eid != "abstain" and eid not in seen_ids:
                        seen_ids.add(eid)
                        reasons_by_eid[eid] = str(raw_score.get("reason") or idea.title)
                        if body.evidence_ids is None:
                            ev_ids.append(eid)

            if body.evidence_pool is None and ev_ids:
                kb_quotes: dict[str, dict[str, Any]] = {}
                kb_url = os.getenv("KB_SERVICE_URL", "").strip().rstrip("/")
                if kb_url:
                    try:
                        async with httpx.AsyncClient(timeout=5.0) as kb_client:
                            kb_resp = await kb_client.post(
                                f"{kb_url}/search",
                                json={"query": idea.title, "top_k": 20, "filters": {}},
                            )
                            if kb_resp.status_code == 200:
                                for item in kb_resp.json().get("items", []):
                                    if isinstance(item, dict) and item.get("evidence_id"):
                                        kb_quotes[str(item["evidence_id"])] = item
                    except httpx.HTTPError:
                        pass

                for eid in ev_ids:
                    if eid in kb_quotes:
                        ev_pool.append(kb_quotes[eid])
                    else:
                        card_id = eid.split("#", 1)[0]
                        ev_pool.append(
                            EvidenceItem(
                                evidence_id=eid,
                                card_id=card_id,
                                quote=reasons_by_eid.get(eid, idea.title),
                                source="kb",
                                url="https://localhost/kb",
                                retrieved_at=date.today(),
                            ).model_dump(mode="json")
                        )

            if body.evidence_ids is None and ev_pool:
                claim_words = {
                    w.lower()
                    for w in body.claim_text.replace(",", " ").replace(".", " ").split()
                    if len(w) >= 4
                }
                if claim_words:
                    scored_ids: list[tuple[float, str]] = []
                    for item in ev_pool:
                        quote_words = {
                            w.lower()
                            for w in str(item.get("quote", ""))
                            .replace(",", " ")
                            .replace(".", " ")
                            .split()
                            if len(w) >= 4
                        }
                        if quote_words:
                            ratio = len(claim_words & quote_words) / len(claim_words)
                            if ratio >= 0.3:
                                scored_ids.append((ratio, str(item["evidence_id"])))
                    if scored_ids:
                        scored_ids.sort(reverse=True)
                        ev_ids = [scored_ids[0][1]]

    orch = _get_orchestrator(request)
    res = await orch.challenge(
        idea_id,
        {
            "claim_text": body.claim_text,
            "evidence_ids": ev_ids,
            "evidence_pool": ev_pool,
        },
    )
    if "defended" not in res:
        results_list = res.get("results") or []
        first = results_list[0] if results_list else {}
        res["defended"] = bool(res.get("overall_supported", False))
        res["reason"] = str(
            first.get("reason")
            or f"Claim verdict: {first.get('verdict', 'NO_EVIDENCE')}"
        )
    return res


@router.post("/ideas/{idea_id}/whatif")
async def whatif_idea(
    idea_id: str,
    body: WhatIfBody,
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Run what-if via M3, persist new IdeaVersion + Verdict, and bust cache."""
    idea = await _get_owned_idea(idea_id, user_id, session)

    change_payload = body.change
    if change_payload is None and body.dimension is not None and body.new_score is not None:
        change_payload = {"dimension": body.dimension, "new_score": body.new_score}
    if change_payload is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide 'change' or ('dimension' and 'new_score')",
        )

    ver_res = await session.execute(
        select(IdeaVersion, VerdictRecord)
        .join(VerdictRecord, VerdictRecord.version_id == IdeaVersion.id)
        .where(IdeaVersion.idea_id == idea.id)
        .order_by(IdeaVersion.version.desc())
        .limit(1)
    )
    row = ver_res.first()
    if row is not None:
        latest_iv, latest_verdict = row
        current_verdict = dict(latest_verdict.payload)
        base_text = latest_iv.text
        next_version_num = latest_iv.version + 1
    elif body.original_verdict is not None:
        current_verdict = body.original_verdict.model_dump(mode="json")
        base_text = idea.title
        next_version_num = body.original_verdict.version + 1
    else:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No verdict found for idea",
        )

    if body.profile is not None:
        profile_payload = body.profile.model_dump(mode="json")
    else:
        prof_res = await session.execute(
            select(Profile).where(Profile.user_id == uuid.UUID(user_id))
        )
        prof_row = prof_res.scalar_one_or_none()
        if prof_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Profile not found",
            )
        profile_payload = {
            "user_id": str(prof_row.user_id),
            "skills": list(prof_row.skills),
            "hours_per_week": prof_row.hours_per_week,
            "weeks_available": prof_row.weeks_available,
            "team_size": prof_row.team_size,
            "compute": prof_row.compute,
            "goal": prof_row.goal,
            "interests": list(prof_row.interests),
        }

    orch = _get_orchestrator(request)
    new_verdict = await orch.whatif(
        idea_id,
        {
            "original_verdict": current_verdict,
            "change": change_payload,
            "profile": profile_payload,
        },
    )

    new_iv = IdeaVersion(
        id=uuid.uuid4(),
        idea_id=idea.id,
        version=int(new_verdict.get("version", next_version_num)),
        text=base_text,
    )
    session.add(new_iv)
    await session.flush()

    new_v = VerdictRecord(
        id=uuid.uuid4(),
        version_id=new_iv.id,
        run_id=str(new_verdict.get("run_id", current_verdict.get("run_id", "whatif"))),
        verdict=str(new_verdict["verdict"]),
        stability=str(new_verdict["stability"]),
        score=float(new_verdict["score"]),
        confidence=float(new_verdict["confidence"]),
        payload=new_verdict,
    )
    session.add(new_v)
    await session.flush()

    await _invalidate_verdict_cache(idea_id)
    return new_verdict


@router.get("/ideas")
async def list_ideas(
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """List current user's ideas with latest verdict summary only."""
    uid = uuid.UUID(user_id)
    ideas_res = await session.execute(
        select(Idea).where(Idea.user_id == uid).order_by(Idea.created_at.desc())
    )
    ideas = list(ideas_res.scalars().all())
    if not ideas:
        return []

    idea_ids = [i.id for i in ideas]
    rows_res = await session.execute(
        select(IdeaVersion, VerdictRecord)
        .outerjoin(VerdictRecord, VerdictRecord.version_id == IdeaVersion.id)
        .where(IdeaVersion.idea_id.in_(idea_ids))
        .order_by(IdeaVersion.version.desc())
    )

    version_counts: dict[uuid.UUID, int] = {}
    latest_by_idea: dict[uuid.UUID, VerdictRecord | None] = {}
    for iv, v in rows_res.all():
        version_counts[iv.idea_id] = version_counts.get(iv.idea_id, 0) + 1
        if iv.idea_id not in latest_by_idea:
            latest_by_idea[iv.idea_id] = v

    out: list[dict[str, Any]] = []
    for idea in ideas:
        latest_v = latest_by_idea.get(idea.id)
        out.append(
            {
                "idea_id": str(idea.id),
                "title": idea.title,
                "latest_verdict": latest_v.verdict if latest_v else None,
                "latest_score": latest_v.score if latest_v else None,
                "created_at": idea.created_at.isoformat(),
                "n_versions": version_counts.get(idea.id, 0),
            }
        )
    return out


@router.get("/ideas/{idea_id}/versions")
async def get_idea_versions(
    idea_id: str,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    """Return all versions and verdicts for an owned idea."""
    idea = await _get_owned_idea(idea_id, user_id, session)
    res = await session.execute(
        select(IdeaVersion, VerdictRecord)
        .join(VerdictRecord, VerdictRecord.version_id == IdeaVersion.id)
        .where(IdeaVersion.idea_id == idea.id)
        .order_by(IdeaVersion.version.asc())
    )
    return [
        {
            "version": iv.version,
            "verdict": v.verdict,
            "score": v.score,
            "stability": v.stability,
            "created_at": v.created_at.isoformat(),
            "payload": v.payload,
        }
        for iv, v in res.all()
    ]


@router.get("/compare")
async def compare_ideas(
    a: Annotated[str, Query()],
    b: Annotated[str, Query()],
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    """Compare the latest verdicts of two owned ideas side-by-side."""
    idea_a = await _get_owned_idea(a, user_id, session)
    idea_b = await _get_owned_idea(b, user_id, session)

    async def _latest_summary(idea_obj: Idea) -> dict[str, Any]:
        res = await session.execute(
            select(IdeaVersion, VerdictRecord)
            .join(VerdictRecord, VerdictRecord.version_id == IdeaVersion.id)
            .where(IdeaVersion.idea_id == idea_obj.id)
            .order_by(IdeaVersion.version.desc())
            .limit(1)
        )
        row = res.first()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No verdict found for idea {idea_obj.id}",
            )
        _, v = row
        dims = {
            str(s["dimension"]): float(s["score"])
            for s in v.payload.get("scores", [])
        }
        return {
            "idea_id": str(idea_obj.id),
            "verdict": v.verdict,
            "score": float(v.score),
            "dimensions": dims,
        }

    sum_a = await _latest_summary(idea_a)
    sum_b = await _latest_summary(idea_b)

    dims_a: dict[str, float] = sum_a["dimensions"]
    dims_b: dict[str, float] = sum_b["dimensions"]
    all_dims = sorted(set(dims_a.keys()) | set(dims_b.keys()))
    deltas = {d: round(dims_b.get(d, 0.0) - dims_a.get(d, 0.0), 2) for d in all_dims}

    diff = float(sum_b["score"]) - float(sum_a["score"])
    if abs(diff) < 1.0:
        winner = "tie"
    elif diff > 0:
        winner = "b"
    else:
        winner = "a"

    return {
        "a": sum_a,
        "b": sum_b,
        "deltas": deltas,
        "winner": winner,
    }
