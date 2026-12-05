"""Idea history, challenge, what-if, and comparison routes."""

from __future__ import annotations

import os
import uuid
from typing import Annotated, Any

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
from services.gateway.src.db.models import Idea, IdeaVersion, VerdictRecord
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
    evidence_ids: list[str]
    evidence_pool: list[EvidenceItem]


class WhatIfBody(BaseModel):
    """Request body for POST /ideas/{idea_id}/whatif."""

    original_verdict: Verdict
    change: dict[str, Any]
    profile: StudentProfile


@router.post("/ideas/{idea_id}/challenge")
async def challenge_idea(
    idea_id: str,
    body: ChallengeBody,
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    """Proxy claim challenge to M3 -> M12 /check."""
    _ = user_id
    orch = _get_orchestrator(request)
    return await orch.challenge(idea_id, body.model_dump(mode="json"))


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
    else:
        current_verdict = body.original_verdict.model_dump(mode="json")
        base_text = idea.title
        next_version_num = body.original_verdict.version + 1

    orch = _get_orchestrator(request)
    new_verdict = await orch.whatif(
        idea_id,
        {
            "original_verdict": current_verdict,
            "change": body.change,
            "profile": body.profile.model_dump(mode="json"),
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
