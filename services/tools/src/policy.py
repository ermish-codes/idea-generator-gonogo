"""Domain allow-list, SSRF guard, rate limiter, and robots.txt policy for M5."""

from __future__ import annotations

import ipaddress
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
import yaml  # type: ignore[import-untyped]

_REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class DomainRule:
    """Per-domain policy loaded from config/allowlist.yaml."""

    requests_per_minute: int = 30
    respect_robots: bool = True


@dataclass
class AllowlistConfig:
    """Allow-list and fetching defaults for M5."""

    user_agent: str
    cache_ttl_seconds: int
    robots_ttl_seconds: int
    request_timeout_seconds: float
    allowed_domains: dict[str, DomainRule] = field(default_factory=dict)


def load_allowlist_config(config_path: Path | None = None) -> AllowlistConfig:
    """Load allow-list settings from YAML, with optional env override."""
    path = config_path or Path(
        os.getenv("TOOLS_ALLOWLIST_PATH", str(_REPO_ROOT / "config" / "allowlist.yaml"))
    )
    if path.is_file():
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    else:
        raw = {}

    domains: dict[str, DomainRule] = {}
    for host, cfg in (raw.get("allowed_domains") or {}).items():
        cfg = cfg or {}
        domains[str(host).lower()] = DomainRule(
            requests_per_minute=int(cfg.get("requests_per_minute", 30)),
            respect_robots=bool(cfg.get("respect_robots", True)),
        )

    env_extra = os.getenv("TOOLS_EXTRA_DOMAINS", "").strip()
    if env_extra:
        for host in env_extra.split(","):
            h = host.strip().lower()
            if h and h not in domains:
                domains[h] = DomainRule()

    return AllowlistConfig(
        user_agent=str(
            raw.get(
                "user_agent",
                "idea-validator-tool-layer/1.0 (+https://github.com/ermish-codes/idea-generator-gonogo)",
            )
        ),
        cache_ttl_seconds=int(raw.get("cache_ttl_seconds", 3600)),
        robots_ttl_seconds=int(raw.get("robots_ttl_seconds", 86400)),
        request_timeout_seconds=float(raw.get("request_timeout_seconds", 15)),
        allowed_domains=domains,
    )


def validate_url_allowed(url: str, config: AllowlistConfig) -> tuple[str, DomainRule]:
    """Validate scheme, non-private host, and allow-list membership."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise PermissionError(f"Blocked URL scheme '{parsed.scheme}'; only http/https allowed")
    host = (parsed.hostname or "").lower()
    if not host:
        raise PermissionError("Missing hostname in URL")

    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        raise PermissionError(f"Blocked local/loopback host '{host}'")

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise PermissionError(f"Blocked private/reserved IP '{host}'")
    except ValueError:
        pass  # Hostname, not literal IP

    rule = config.allowed_domains.get(host)
    if rule is None:
        raise PermissionError(f"Domain '{host}' is not in the M5 allow-list")
    return host, rule


class SlidingWindowRateLimiter:
    """In-memory per-domain sliding-window rate limiter (1-minute window)."""

    def __init__(self) -> None:
        self._timestamps: dict[str, list[float]] = {}

    def check_and_consume(self, domain: str, limit_per_minute: int) -> bool:
        """Return True and record hit if under limit; False if rate-limited."""
        now = time.monotonic()
        cutoff = now - 60.0
        hits = [ts for ts in self._timestamps.get(domain, []) if ts > cutoff]
        if len(hits) >= limit_per_minute:
            self._timestamps[domain] = hits
            return False
        hits.append(now)
        self._timestamps[domain] = hits
        return True


class RobotsCache:
    """Fetch and cache robots.txt policies per domain."""

    def __init__(self, ttl_seconds: int = 86400) -> None:
        self._ttl_seconds = ttl_seconds
        self._entries: dict[str, tuple[float, RobotFileParser]] = {}

    async def is_allowed(
        self,
        url: str,
        user_agent: str,
        client: httpx.AsyncClient,
    ) -> bool:
        """Check robots.txt for the target URL, caching per scheme://netloc."""
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        now = time.monotonic()
        cached = self._entries.get(origin)
        if cached is not None and (now - cached[0]) < self._ttl_seconds:
            return cached[1].can_fetch(user_agent, url)

        parser = RobotFileParser()
        robots_url = f"{origin}/robots.txt"
        parser.set_url(robots_url)
        try:
            resp = await client.get(
                robots_url,
                headers={"User-Agent": user_agent},
                timeout=5.0,
            )
            if resp.status_code == 200:
                parser.parse(resp.text.splitlines())
            else:
                parser.parse(["User-agent: *", "Allow: /"])
        except httpx.HTTPError:
            parser.parse(["User-agent: *", "Allow: /"])

        self._entries[origin] = (now, parser)
        return parser.can_fetch(user_agent, url)
