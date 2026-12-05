"""M5 Tool Layer HTTP client and per-source rate limiter for M4 Scouts.

All external network requests MUST go through M5 POST /fetch.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
from typing import Any

import httpx
import structlog

logger = structlog.get_logger("m4-scouts")


def make_card_id(source: str, external_key: str) -> str:
    """Create a deterministic IdeaCard ID from source and canonical URL/key."""
    digest = hashlib.sha256(f"{source}:{external_key}".encode()).hexdigest()[:10]
    return f"card_{digest}"


class SourceRateLimiter:
    """Async per-source minimum-interval rate limiter."""

    def __init__(self, min_intervals: dict[str, float] | None = None) -> None:
        self._min_intervals = min_intervals or {
            "hackernews": 0.05,
            "github": 0.25,
            "reddit": 0.5,
            "producthunt": 0.5,
            "devto": 0.2,
            "stackexchange": 0.2,
        }
        self._last_call: dict[str, float] = {}

    async def wait(self, source: str) -> None:
        interval = self._min_intervals.get(source, 0.2)
        now = time.monotonic()
        last = self._last_call.get(source, 0.0)
        delta = interval - (now - last)
        if delta > 0:
            await asyncio.sleep(delta)
        self._last_call[source] = time.monotonic()


class M5FetchClient:
    """Client that routes all external fetches strictly through M5 POST /fetch."""

    def __init__(
        self,
        tools_url: str | None = None,
        http_client: httpx.AsyncClient | None = None,
        rate_limiter: SourceRateLimiter | None = None,
        max_retries: int = 2,
    ) -> None:
        base_url = (
            tools_url
            or os.getenv("TOOLS_SERVICE_URL")
            or os.getenv("TOOLS_URL")
            or "http://localhost:8005"
        )
        self.tools_url = base_url.rstrip("/")
        self._client = http_client
        self.rate_limiter = rate_limiter or SourceRateLimiter()
        self.max_retries = max_retries

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=20.0)
        return self._client

    async def fetch(self, url: str, source: str, purpose: str = "scout") -> dict[str, Any]:
        """Call M5 POST /fetch with retries and backoff on transient errors/429."""
        client = await self._get_client()
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            await self.rate_limiter.wait(source)
            try:
                resp = await client.post(
                    f"{self.tools_url}/fetch",
                    json={"url": url, "source": source, "purpose": purpose},
                )
                if (resp.status_code == 429 or resp.status_code >= 500) and attempt < self.max_retries:
                    await asyncio.sleep(0.2 * (2**attempt))
                    continue
                resp.raise_for_status()
                data = resp.json()
                return dict(data) if isinstance(data, dict) else {}
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                logger.warning(
                    "m5_fetch_retry",
                    source=source,
                    url=url,
                    attempt=attempt + 1,
                    error=str(exc),
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(0.2 * (2**attempt))
        raise RuntimeError(f"M5 fetch failed for {url} ({source}): {last_exc}")
