"""Redis-backed per-user and per-IP rate limiting."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from prometheus_client import Counter
from redis.exceptions import RedisError

from services.gateway.src.auth.security import require_user
from services.gateway.src.cache.redis_client import get_redis

GATEWAY_RATE_LIMIT_HITS_TOTAL = Counter(
    "gateway_rate_limit_hits_total",
    "Total requests rejected by rate limiting",
    ["endpoint"],
)


def rate_limit(
    key_prefix: str,
    max_calls: int,
    window_seconds: int,
) -> Callable[[str], Coroutine[Any, Any, None]]:
    """Return a FastAPI dependency enforcing per-user Redis rate limits."""

    async def _dependency(
        user_id: Annotated[str, Depends(require_user)],
    ) -> None:
        redis = get_redis()
        key = f"ratelimit:{key_prefix}:{user_id}"
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
        if count > max_calls:
            ttl = await redis.ttl(key)
            GATEWAY_RATE_LIMIT_HITS_TOTAL.labels(endpoint=key_prefix).inc()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={"retry_after": max(1, int(ttl))},
            )

    return _dependency


async def check_ip_rate_limit(
    request: Request,
    max_calls: int = 100,
    window_seconds: int = 60,
) -> None:
    """Enforce fallback per-IP rate limit (100 req/min); fails open if Redis down."""
    client_ip = request.client.host if request.client else "unknown"
    key = f"ratelimit:ip:{client_ip}"
    try:
        redis = get_redis()
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
        if count > max_calls:
            ttl = await redis.ttl(key)
            GATEWAY_RATE_LIMIT_HITS_TOTAL.labels(endpoint="ip_global").inc()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={"retry_after": max(1, int(ttl))},
            )
    except (RedisError, OSError):
        return
