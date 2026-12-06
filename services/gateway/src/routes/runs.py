"""Run lifecycle proxy routes (/validate, /discover, /runs/*)."""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from prometheus_client import Gauge
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from schemas.profile import StudentProfile
from services.gateway.src.auth.security import require_user, require_user_or_query
from services.gateway.src.cache.redis_client import get_redis
from services.gateway.src.clients.orchestrator_client import OrchestratorClient
from services.gateway.src.db.models import Profile
from services.gateway.src.db.session import get_session
from services.gateway.src.middleware.rate_limit import rate_limit

router = APIRouter(tags=["runs"])

GATEWAY_SSE_ACTIVE_CONNECTIONS = Gauge(
    "gateway_sse_active_connections",
    "Currently active SSE proxy connections",
)


def _get_orchestrator(request: Request) -> OrchestratorClient:
    orch = getattr(request.app.state, "orchestrator", None)
    if isinstance(orch, OrchestratorClient):
        return orch
    url = os.getenv("ORCHESTRATOR_URL", "http://localhost:8003")
    orch = OrchestratorClient(url)
    request.app.state.orchestrator = orch
    return orch


async def _resolve_profile(
    provided: StudentProfile | None,
    user_id: str,
    session: AsyncSession,
) -> dict[str, Any]:
    if provided is not None:
        data = provided.model_dump(mode="json")
        data["user_id"] = user_id
        return data

    uid = uuid.UUID(user_id)
    res = await session.execute(select(Profile).where(Profile.user_id == uid))
    row = res.scalar_one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found; create profile before validating",
        )
    return {
        "user_id": str(row.user_id),
        "skills": list(row.skills),
        "hours_per_week": row.hours_per_week,
        "weeks_available": row.weeks_available,
        "team_size": row.team_size,
        "compute": row.compute,
        "goal": row.goal,
        "interests": list(row.interests),
    }


async def _verify_run_owner(run_id: str, user_id: str) -> None:
    redis = get_redis()
    owner = await redis.get(f"run_owner:{run_id}")
    if owner != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: run belongs to another user or ownership unknown",
        )


class ValidateBody(BaseModel):
    """Request body for POST /validate."""

    idea_text: str
    profile: StudentProfile | None = None


class DiscoverBody(BaseModel):
    """Request body for POST /discover."""

    niche: str | None = None
    profile: StudentProfile | None = None


class ApproveBody(BaseModel):
    """Request body for POST /runs/{run_id}/approve."""

    action: str
    decision: Literal["approved", "declined"]


class AnswerBody(BaseModel):
    """Request body for POST /runs/{run_id}/answer."""

    question_id: str
    answer: str


@router.post(
    "/validate",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit("validate", 3, 600))],
)
async def validate_idea(
    body: ValidateBody,
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, str]:
    """Start an idea validation run via M3 Orchestrator."""
    profile_dict = await _resolve_profile(body.profile, user_id, session)
    orch = _get_orchestrator(request)
    res = await orch.validate(body.idea_text, profile_dict)
    run_id = str(res["run_id"])

    redis = get_redis()
    await redis.set(f"run_owner:{run_id}", user_id, ex=86400)
    return {"run_id": run_id, "events_url": f"/runs/{run_id}/events"}


@router.post(
    "/discover",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit("discover", 3, 600))],
)
async def discover_ideas(
    body: DiscoverBody,
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, str]:
    """Start an idea discovery run via M3 Orchestrator."""
    profile_dict = await _resolve_profile(body.profile, user_id, session)
    orch = _get_orchestrator(request)
    res = await orch.discover(body.niche, profile_dict)
    run_id = str(res["run_id"])

    redis = get_redis()
    await redis.set(f"run_owner:{run_id}", user_id, ex=86400)
    return {"run_id": run_id}


@router.get("/runs/{run_id}")
async def get_run(
    run_id: str,
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    """Fetch run status and result from M3 Orchestrator."""
    await _verify_run_owner(run_id, user_id)
    orch = _get_orchestrator(request)
    return await orch.get_run(run_id)


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: str,
    request: Request,
    user_id: Annotated[str, Depends(require_user_or_query)],
) -> StreamingResponse:
    """Pass through SSE events from M3 Orchestrator without buffering."""
    await _verify_run_owner(run_id, user_id)
    orch = _get_orchestrator(request)

    async def _stream() -> AsyncIterator[bytes]:
        GATEWAY_SSE_ACTIVE_CONNECTIONS.inc()
        try:
            async with orch.events(run_id) as resp:
                async for chunk in resp.aiter_bytes():
                    yield chunk
        except (asyncio.CancelledError, GeneratorExit):
            return
        finally:
            GATEWAY_SSE_ACTIVE_CONNECTIONS.dec()

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/runs/{run_id}/approve")
async def approve_run(
    run_id: str,
    body: ApproveBody,
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    """Forward human approval decision to M3 Orchestrator."""
    await _verify_run_owner(run_id, user_id)
    orch = _get_orchestrator(request)
    return await orch.approve(run_id, body.action, body.decision)


@router.post("/runs/{run_id}/answer")
async def answer_run(
    run_id: str,
    body: AnswerBody,
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, Any]:
    """Forward user answer to M3 Orchestrator."""
    await _verify_run_owner(run_id, user_id)
    orch = _get_orchestrator(request)
    return await orch.answer(run_id, body.question_id, body.answer)


@router.get("/runs")
async def list_runs(
    request: Request,
    user_id: Annotated[str, Depends(require_user)],
) -> dict[str, list[dict[str, Any]]]:
    """List runs owned by the authenticated user."""
    orch = _get_orchestrator(request)
    res = await orch.list_runs()
    redis = get_redis()
    owned: list[dict[str, Any]] = []
    for item in res.get("runs", []):
        rid = str(item.get("run_id", ""))
        if rid and await redis.get(f"run_owner:{rid}") == user_id:
            owned.append(item)
    return {"runs": owned}
