"""Tests for Redis-backed rate_limit dependency."""

from __future__ import annotations

import fakeredis.aioredis
import pytest
from fastapi import HTTPException

from services.gateway.src.middleware.rate_limit import rate_limit


@pytest.mark.asyncio
async def test_rate_limit_allows_under_threshold(
    fake_redis: fakeredis.aioredis.FakeRedis,
) -> None:
    _ = fake_redis
    dep = rate_limit("test_rl", max_calls=3, window_seconds=60)
    await dep(user_id="u_1")
    await dep(user_id="u_1")
    await dep(user_id="u_1")


@pytest.mark.asyncio
async def test_rate_limit_blocks_over_threshold(
    fake_redis: fakeredis.aioredis.FakeRedis,
) -> None:
    _ = fake_redis
    dep = rate_limit("test_block", max_calls=2, window_seconds=60)
    await dep(user_id="u_2")
    await dep(user_id="u_2")
    with pytest.raises(HTTPException) as exc_info:
        await dep(user_id="u_2")
    assert exc_info.value.status_code == 429


@pytest.mark.asyncio
async def test_rate_limit_window_expires(
    fake_redis: fakeredis.aioredis.FakeRedis,
) -> None:
    dep = rate_limit("test_exp", max_calls=1, window_seconds=60)
    await dep(user_id="u_3")
    await fake_redis.delete("ratelimit:test_exp:u_3")
    await dep(user_id="u_3")
