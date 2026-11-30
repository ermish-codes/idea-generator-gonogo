"""Tests for versioned Redis cache keys and async cache operations."""

from __future__ import annotations

import fakeredis.aioredis
import pytest

from services.gateway.src.cache.redis_client import (
    KEY_PREFIX,
    get_search,
    get_verdict,
    incr_hit,
    incr_miss,
    search_key,
    set_search,
    set_verdict,
    verdict_key,
)


def test_verdict_key_includes_all_versions() -> None:
    key = verdict_key("idea_42", profile_version=3, rubric_version="r5", weights_version="w2")
    assert key.startswith(KEY_PREFIX)
    assert "verdict:idea_42:pv3:rvr5:wvw2" in key


def test_search_key_is_stable_for_same_input() -> None:
    k1 = search_key("ai tutor for calculus", "f1")
    k2 = search_key("ai tutor for calculus", "f1")
    assert k1 == k2
    assert k1.startswith(f"{KEY_PREFIX}search:")


def test_search_key_changes_when_filters_version_changes() -> None:
    k1 = search_key("ai tutor for calculus", "f1")
    k2 = search_key("ai tutor for calculus", "f2")
    assert k1 != k2


@pytest.mark.asyncio
async def test_set_get_verdict_roundtrip(
    fake_redis: fakeredis.aioredis.FakeRedis,
) -> None:
    payload = {"verdict": "GO", "score": 74.0}
    await set_verdict("idea_1", 1, "r5", "w2", payload, client=fake_redis)  # type: ignore[arg-type]
    cached = await get_verdict("idea_1", 1, "r5", "w2", client=fake_redis)  # type: ignore[arg-type]
    assert cached == payload


@pytest.mark.asyncio
async def test_ttl_is_set(fake_redis: fakeredis.aioredis.FakeRedis) -> None:
    await set_verdict("idea_ttl", 2, "r5", "w2", {"verdict": "PIVOT"}, ttl=120, client=fake_redis)  # type: ignore[arg-type]
    key = verdict_key("idea_ttl", 2, "r5", "w2")
    ttl = await fake_redis.ttl(key)
    assert 0 < ttl <= 120


@pytest.mark.asyncio
async def test_miss_returns_none(fake_redis: fakeredis.aioredis.FakeRedis) -> None:
    result = await get_verdict("missing_idea", 1, "r5", "w2", client=fake_redis)  # type: ignore[arg-type]
    assert result is None
    assert await get_search("missing_query", "f1", client=fake_redis) is None  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_search_roundtrip_and_hit_miss_counters(
    fake_redis: fakeredis.aioredis.FakeRedis,
) -> None:
    await set_search("devtools", "v1", {"items": [1, 2]}, ttl=60, client=fake_redis)  # type: ignore[arg-type]
    assert await get_search("devtools", "v1", client=fake_redis) == {"items": [1, 2]}  # type: ignore[arg-type]

    await incr_hit("verdict", client=fake_redis)  # type: ignore[arg-type]
    await incr_miss("verdict", client=fake_redis)  # type: ignore[arg-type]
    assert await fake_redis.get(f"{KEY_PREFIX}cache_hits:verdict") == "1"
    assert await fake_redis.get(f"{KEY_PREFIX}cache_misses:verdict") == "1"
