"""Profile routes: GET /profile and PUT /profile."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from schemas.profile import StudentProfile
from services.gateway.src.auth.security import require_user
from services.gateway.src.db.models import Profile
from services.gateway.src.db.session import get_session

router = APIRouter(tags=["profile"])


class ProfileUpdate(BaseModel):
    """StudentProfile fields excluding user_id (derived from JWT)."""

    skills: list[str]
    hours_per_week: int = Field(gt=0)
    weeks_available: int = Field(gt=0)
    team_size: int = Field(gt=0)
    compute: Literal["laptop", "free_gpu", "paid"]
    goal: Literal["startup", "portfolio", "course_project"]
    interests: list[str]


class ProfileResponse(StudentProfile):
    """StudentProfile response including cache-busting version."""

    version: int


@router.get("/profile", response_model=ProfileResponse)
async def get_profile(
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProfileResponse:
    """Return the authenticated user's profile or 404 if not yet created."""
    uid = uuid.UUID(user_id)
    result = await session.execute(select(Profile).where(Profile.user_id == uid))
    profile = result.scalar_one_or_none()
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found",
        )
    return ProfileResponse(
        user_id=str(profile.user_id),
        skills=list(profile.skills),
        hours_per_week=profile.hours_per_week,
        weeks_available=profile.weeks_available,
        team_size=profile.team_size,
        compute=profile.compute,  # type: ignore[arg-type]
        goal=profile.goal,  # type: ignore[arg-type]
        interests=list(profile.interests),
        version=profile.version,
    )


@router.put("/profile", response_model=ProfileResponse)
async def upsert_profile(
    body: ProfileUpdate,
    user_id: Annotated[str, Depends(require_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProfileResponse:
    """Create or update the authenticated user's profile, bumping version."""
    uid = uuid.UUID(user_id)
    result = await session.execute(select(Profile).where(Profile.user_id == uid))
    profile = result.scalar_one_or_none()

    if profile is None:
        profile = Profile(
            user_id=uid,
            skills=body.skills,
            hours_per_week=body.hours_per_week,
            weeks_available=body.weeks_available,
            team_size=body.team_size,
            compute=body.compute,
            goal=body.goal,
            interests=body.interests,
            version=1,
        )
        session.add(profile)
    else:
        profile.skills = body.skills
        profile.hours_per_week = body.hours_per_week
        profile.weeks_available = body.weeks_available
        profile.team_size = body.team_size
        profile.compute = body.compute
        profile.goal = body.goal
        profile.interests = body.interests
        profile.version += 1

    await session.flush()
    await session.refresh(profile)

    return ProfileResponse(
        user_id=str(profile.user_id),
        skills=list(profile.skills),
        hours_per_week=profile.hours_per_week,
        weeks_available=profile.weeks_available,
        team_size=profile.team_size,
        compute=profile.compute,  # type: ignore[arg-type]
        goal=profile.goal,  # type: ignore[arg-type]
        interests=list(profile.interests),
        version=profile.version,
    )
