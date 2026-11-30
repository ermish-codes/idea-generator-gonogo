"""Authentication routes: /auth/register and /auth/login."""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.gateway.src.auth.security import (
    create_token,
    hash_password,
    verify_password,
)
from services.gateway.src.db.models import User
from services.gateway.src.db.session import get_session

router = APIRouter(prefix="/auth", tags=["auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthRequest(BaseModel):
    """Request payload for register and login."""

    email: str
    password: str = Field(min_length=8)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _EMAIL_RE.match(normalized):
            raise ValueError("Invalid email address")
        return normalized


class AuthResponse(BaseModel):
    """Response payload containing user_id, email, and JWT."""

    user_id: str
    email: str
    token: str


@router.post("/register", response_model=AuthResponse)
async def register(
    body: AuthRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuthResponse:
    """Register a new user account and return a JWT."""
    existing = await session.execute(select(User).where(User.email == body.email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    user = User(email=body.email, hash=hash_password(body.password))
    session.add(user)
    await session.flush()
    await session.refresh(user)

    uid = str(user.id)
    return AuthResponse(
        user_id=uid,
        email=user.email,
        token=create_token(uid, user.email),
    )


@router.post("/login", response_model=AuthResponse)
async def login(
    body: AuthRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AuthResponse:
    """Authenticate an existing user and return a JWT."""
    result = await session.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(body.password, user.hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    uid = str(user.id)
    return AuthResponse(
        user_id=uid,
        email=user.email,
        token=create_token(uid, user.email),
    )
