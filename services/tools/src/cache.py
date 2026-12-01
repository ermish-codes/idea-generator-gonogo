"""Response cache for M5 Tool Layer (Redis with in-memory fallback)."""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError


def _cache_key(url: str, purpose: str) -> str:
    digest = hashlib.sha256(f"{purpose}:{url}".encode()).hexdigest()[:24]
    return f"tools:fetch:{digest}"


class FetchCache:
    """Async cache supporting Redis with automatic in-memory TTL fallback."""

    def __init__(self, ttl_seconds: int = 3600, redis_url: str | None = None) -> None:
        self._ttl_seconds = ttl_seconds
        self._redis_url = redis_url if redis_url is not None else os.getenv("REDIS_URL", "")
        self._redis: aioredis.Redis | None = None
        self._memory: dict[str, tuple[float, dict[str, Any]]] = {}

    def _get_redis(self) -> aioredis.Redis | None:
        if not self._redis_url:
            return None
        if self._redis is None:
            self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
        return self._redis

    async def get(self, url: str, purpose: str) -> dict[str, Any] | None:
        key = _cache_key(url, purpose)
        redis_client = self._get_redis()
        if redis_client is not None:
            try:
                raw = await redis_client.get(key)
                if raw is not None:
                    data = json.loads(raw)
                    return dict(data) if isinstance(data, dict) else None
                return None
            except (RedisError, OSError):
                pass

        entry = self._memory.get(key)
        if entry is None:
            return None
        expires_at, payload = entry
        if time.monotonic() > expires_at:
            self._memory.pop(key, None)
            return None
        return dict(payload)

    async def set(self, url: str, purpose: str, payload: dict[str, Any]) -> None:
        key = _cache_key(url, purpose)
        redis_client = self._get_redis()
        if redis_client is not None:
            try:
                await redis_client.set(key, json.dumps(payload), ex=self._ttl_seconds)
                return
            except (RedisError, OSError):
                pass

        self._memory[key] = (time.monotonic() + self._ttl_seconds, dict(payload))

    async def ping(self) -> bool:
        redis_client = self._get_redis()
        if redis_client is None:
            return True
        try:
            return bool(await redis_client.ping())
        except (RedisError, OSError):
            return False
