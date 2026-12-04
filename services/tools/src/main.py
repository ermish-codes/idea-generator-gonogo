"""M5 Tool Layer: the single controlled internet exit for Idea Validator."""

from __future__ import annotations

import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import structlog
from fastapi import FastAPI, HTTPException, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.tools.src.cache import FetchCache
from services.tools.src.policy import (
    AllowlistConfig,
    RobotsCache,
    SlidingWindowRateLimiter,
    load_allowlist_config,
    validate_url_allowed,
)
from services.tools.src.sanitiser import sanitise_content

logger = structlog.get_logger("m5-tools")

FETCH_REQUESTS_TOTAL = Counter(
    "tools_fetch_requests_total",
    "Total fetch requests handled by M5 Tool Layer",
    ["source", "status"],
)
FETCH_LATENCY_SECONDS = Histogram(
    "tools_fetch_latency_seconds",
    "Latency of M5 /fetch requests in seconds",
    ["source"],
)
TOOLS_CACHE_HITS_TOTAL = Counter(
    "tools_cache_hits_total",
    "M5 cache hits",
    ["source"],
)
TOOLS_BLOCKED_DOMAIN_TOTAL = Counter(
    "tools_blocked_domain_total",
    "Blocked non-allowlisted or SSRF fetch attempts",
    ["source"],
)
TOOLS_ROBOTS_BLOCKED_TOTAL = Counter(
    "tools_robots_blocked_total",
    "Fetch attempts blocked by robots.txt",
    ["source"],
)
TOOLS_INJECTIONS_STRIPPED_TOTAL = Counter(
    "tools_injections_stripped_total",
    "Prompt-injection patterns stripped by M5 sanitiser",
    ["source"],
)


class FetchRequest(BaseModel):
    """Input payload for POST /fetch (matches schemas/README.md)."""

    url: str = Field(min_length=8)
    source: str = Field(default="unknown", min_length=1)
    purpose: str = Field(default="scout", min_length=1)
    headers: dict[str, str] = Field(default_factory=dict)
    bypass_cache: bool = False


class FetchResponse(BaseModel):
    """Sanitised fetch output returned to M4 Scouts / callers."""

    url: str
    source: str
    html: str
    text: str
    fetched_at: str
    sanitised: bool
    injection_detected: bool = False
    stripped_patterns: list[str] = Field(default_factory=list)
    status_code: int = 200
    cache_hit: bool = False


class ToolLayerState:
    """Mutable runtime dependencies (easily overridden in tests)."""

    def __init__(self) -> None:
        self.config: AllowlistConfig = load_allowlist_config()
        self.rate_limiter = SlidingWindowRateLimiter()
        self.robots_cache = RobotsCache(ttl_seconds=self.config.robots_ttl_seconds)
        self.cache = FetchCache(ttl_seconds=self.config.cache_ttl_seconds)
        self.http_client: httpx.AsyncClient | None = None

    def get_http_client(self) -> httpx.AsyncClient:
        if self.http_client is None:
            self.http_client = httpx.AsyncClient(
                follow_redirects=False,
                timeout=self.config.request_timeout_seconds,
            )
        return self.http_client


state = ToolLayerState()
app = FastAPI(title="M5 Tool Layer", version="1.0.0")


@app.post("/fetch", response_model=FetchResponse)
async def fetch_url(req: FetchRequest) -> FetchResponse:
    """Fetch an allow-listed public URL, enforcing robots.txt, rate limits, cache, and sanitisation."""
    start = time.perf_counter()
    try:
        host, rule = validate_url_allowed(req.url, state.config)
    except PermissionError as exc:
        TOOLS_BLOCKED_DOMAIN_TOTAL.labels(source=req.source).inc()
        FETCH_REQUESTS_TOTAL.labels(source=req.source, status="403_domain").inc()
        logger.warning("blocked_domain", url=req.url, source=req.source, reason=str(exc))
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    if not req.bypass_cache:
        cached = await state.cache.get(req.url, req.purpose)
        if cached is not None:
            TOOLS_CACHE_HITS_TOTAL.labels(source=req.source).inc()
            FETCH_REQUESTS_TOTAL.labels(source=req.source, status="200_cache").inc()
            FETCH_LATENCY_SECONDS.labels(source=req.source).observe(time.perf_counter() - start)
            cached["cache_hit"] = True
            return FetchResponse(**cached)

    if not state.rate_limiter.check_and_consume(host, rule.requests_per_minute):
        FETCH_REQUESTS_TOTAL.labels(source=req.source, status="429").inc()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded for domain '{host}' ({rule.requests_per_minute}/min)",
        )

    client = state.get_http_client()
    if rule.respect_robots:
        allowed = await state.robots_cache.is_allowed(req.url, state.config.user_agent, client)
        if not allowed:
            TOOLS_ROBOTS_BLOCKED_TOTAL.labels(source=req.source).inc()
            FETCH_REQUESTS_TOTAL.labels(source=req.source, status="403_robots").inc()
            logger.warning("blocked_robots", url=req.url, source=req.source)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Blocked by robots.txt on '{host}'",
            )

    headers = {"User-Agent": state.config.user_agent, **req.headers}
    # Inject optional official API credentials configured in M5 secrets (never passed from clients)
    if host == "api.github.com" and os.getenv("GITHUB_TOKEN") and "Authorization" not in headers:
        headers["Authorization"] = f"Bearer {os.getenv('GITHUB_TOKEN')}"

    try:
        upstream = await client.get(req.url, headers=headers)
    except httpx.HTTPError as exc:
        FETCH_REQUESTS_TOTAL.labels(source=req.source, status="502").inc()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Upstream fetch error for '{host}': {exc}",
        ) from exc

    san = sanitise_content(upstream.text)
    if san.injection_detected:
        TOOLS_INJECTIONS_STRIPPED_TOTAL.labels(source=req.source).inc()
        logger.warning(
            "injection_stripped",
            url=req.url,
            source=req.source,
            patterns=san.stripped_patterns,
        )

    payload: dict[str, Any] = {
        "url": req.url,
        "source": req.source,
        "html": san.html,
        "text": san.text,
        "fetched_at": datetime.now(UTC).isoformat(),
        "sanitised": san.sanitised,
        "injection_detected": san.injection_detected,
        "stripped_patterns": san.stripped_patterns,
        "status_code": upstream.status_code,
        "cache_hit": False,
    }
    if 200 <= upstream.status_code < 300:
        await state.cache.set(req.url, req.purpose, payload)

    FETCH_REQUESTS_TOTAL.labels(source=req.source, status=str(upstream.status_code)).inc()
    FETCH_LATENCY_SECONDS.labels(source=req.source).observe(time.perf_counter() - start)
    return FetchResponse(**payload)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/ready")
async def ready(response: Response) -> dict[str, str]:
    """Readiness probe verifying cache/allow-list availability."""
    if not state.config.allowed_domains:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "reason": "empty_allowlist"}
    redis_ok = await state.cache.ping()
    if not redis_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "reason": "redis_unreachable"}
    return {"status": "ready"}


@app.get("/metrics")
async def metrics() -> Response:
    """Expose Prometheus text-format metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
