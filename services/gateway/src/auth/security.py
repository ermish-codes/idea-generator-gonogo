"""Password hashing and JWT authentication utilities for the gateway."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext

JWTError = jwt.PyJWTError

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_bearer_scheme = HTTPBearer(auto_error=False)
_ALGORITHM = "HS256"


def _get_jwt_secret() -> str:
    return os.getenv("JWT_SECRET", "change-me-in-production-dev-secret-key")


def hash_password(plain: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return str(_pwd_context.hash(plain))


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    return bool(_pwd_context.verify(plain, hashed))


def create_token(
    user_id: str,
    email: str,
    expires_minutes: int = 1440,
) -> str:
    """Create a signed HS256 JWT for the given user."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
    }
    return str(jwt.encode(payload, _get_jwt_secret(), algorithm=_ALGORITHM))


def verify_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT; raises JWTError if invalid or expired."""
    decoded = jwt.decode(token, _get_jwt_secret(), algorithms=[_ALGORITHM])
    return dict(decoded)


def _validate_token_str(raw_token: str) -> str:
    try:
        payload = verify_token(raw_token)
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_id


def require_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> str:
    """FastAPI dependency that extracts and verifies the Bearer token, returning user_id."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _validate_token_str(credentials.credentials)


def require_user_or_query(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    token: Annotated[str | None, Query()] = None,
) -> str:
    """Verify Bearer token or ?token= query param (for browser EventSource SSE)."""
    if credentials is not None and credentials.scheme.lower() == "bearer":
        return _validate_token_str(credentials.credentials)
    if token:
        return _validate_token_str(token)
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing authentication token",
        headers={"WWW-Authenticate": "Bearer"},
    )
