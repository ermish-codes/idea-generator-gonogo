"""Health, readiness, and Prometheus metrics routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from services._shared.metrics import safe_counter, safe_histogram
from services.gateway.src.cache.redis_client import get_redis
from services.gateway.src.db.session import get_session

router = APIRouter(tags=["observability"])

HTTP_REQUESTS_TOTAL = safe_counter(
    "http_requests_total",
    "Total HTTP requests handled by the gateway",
    ["method", "path", "status"],
)
HTTP_REQUEST_DURATION_SECONDS = safe_histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
)


@router.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, str]:
    """Readiness probe verifying Postgres and Redis connectivity."""
    try:
        await session.execute(text("SELECT 1"))
        redis = get_redis()
        await redis.ping()
    except (SQLAlchemyError, RedisError, OSError, RuntimeError):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}
    return {"status": "ready"}


@router.get("/metrics")
async def metrics() -> Response:
    """Expose Prometheus text-format metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
