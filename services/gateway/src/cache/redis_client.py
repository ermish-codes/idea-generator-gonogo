"""Async Redis cache client and versioned cache-key helpers."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

import redis.asyncio as aioredis

from services._shared.metrics import safe_counter

KEY_PREFIX = "idea_validator:"

CACHE_HITS_TOTAL = safe_counter(
    "cache_hits_total",
    "Total number of cache hits",
    ["cache_type"],
)
CACHE_MISSES_TOTAL = safe_counter(
    "cache_misses_total",
    "Total number of cache misses",
    ["cache_type"],
)

_redis_client: aioredis.Redis | None = None


def get_redis_url() -> str:
    """Return REDIS_URL from environment."""
    return os.getenv("REDIS_URL", "redis://localhost:6379/0")


def get_redis() -> aioredis.Redis:
    """Return the shared async Redis client."""
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(get_redis_url(), decode_responses=True)
    return _redis_client


def set_redis_client(client: aioredis.Redis | None) -> None:
    """Override the shared async Redis client (useful for testing)."""
    global _redis_client
    _redis_client = client


def verdict_key(
    idea_id: str,
    profile_version: int,
    rubric_version: str,
    weights_version: str,
) -> str:
    """Build versioned cache key for a computed verdict."""
    return (
        f"{KEY_PREFIX}verdict:{idea_id}"
        f":pv{profile_version}:rv{rubric_version}:wv{weights_version}"
    )


def search_key(query: str, filters_version: str) -> str:
    """Build versioned cache key for a search query."""
    digest = hashlib.sha256(query.encode("utf-8")).hexdigest()[:16]
    return f"{KEY_PREFIX}search:{digest}:fv{filters_version}"


async def get_verdict(
    idea_id: str,
    profile_version: int,
    rubric_version: str,
    weights_version: str,
    client: aioredis.Redis | None = None,
) -> dict[str, Any] | None:
    """Fetch a cached verdict payload or return None on miss."""
    redis = client or get_redis()
    key = verdict_key(idea_id, profile_version, rubric_version, weights_version)
    raw = await redis.get(key)
    if raw is None:
        return None
    data = json.loads(raw)
    return dict(data) if isinstance(data, dict) else None


async def set_verdict(
    idea_id: str,
    profile_version: int,
    rubric_version: str,
    weights_version: str,
    payload: dict[str, Any],
    ttl: int = 3600,
    client: aioredis.Redis | None = None,
) -> None:
    """Cache a verdict payload as JSON with a TTL in seconds."""
    redis = client or get_redis()
    key = verdict_key(idea_id, profile_version, rubric_version, weights_version)
    await redis.set(key, json.dumps(payload), ex=ttl)


async def get_search(
    query: str,
    filters_version: str,
    client: aioredis.Redis | None = None,
) -> dict[str, Any] | None:
    """Fetch a cached search payload or return None on miss."""
    redis = client or get_redis()
    key = search_key(query, filters_version)
    raw = await redis.get(key)
    if raw is None:
        return None
    data = json.loads(raw)
    return dict(data) if isinstance(data, dict) else None


async def set_search(
    query: str,
    filters_version: str,
    payload: dict[str, Any],
    ttl: int = 600,
    client: aioredis.Redis | None = None,
) -> None:
    """Cache a search payload as JSON with a TTL in seconds."""
    redis = client or get_redis()
    key = search_key(query, filters_version)
    await redis.set(key, json.dumps(payload), ex=ttl)


async def incr_hit(cache_type: str, client: aioredis.Redis | None = None) -> None:
    """Increment cache hit counter in Prometheus and Redis."""
    CACHE_HITS_TOTAL.labels(cache_type=cache_type).inc()
    redis = client or get_redis()
    await redis.incr(f"{KEY_PREFIX}cache_hits:{cache_type}")


async def incr_miss(cache_type: str, client: aioredis.Redis | None = None) -> None:
    """Increment cache miss counter in Prometheus and Redis."""
    CACHE_MISSES_TOTAL.labels(cache_type=cache_type).inc()
    redis = client or get_redis()
    await redis.incr(f"{KEY_PREFIX}cache_misses:{cache_type}")
