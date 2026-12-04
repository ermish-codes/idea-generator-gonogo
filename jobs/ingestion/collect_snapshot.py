"""Collect >= 1,500 real IdeaCards from >= 3 public APIs via M5 Tool Layer into offline snapshot."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import httpx

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.idea_card import IdeaCard
from services.scouts.src.client import M5FetchClient, SourceRateLimiter
from services.scouts.src.connectors import (
    scout_devto,
    scout_github,
    scout_hackernews,
    scout_stackexchange,
)
from services.tools.src.main import app as tools_app

SNAPSHOT_PATH = _REPO_ROOT / "data" / "snapshot" / "cards_snapshot.jsonl"

HN_QUERIES = [
    "Show HN",
    "Ask HN",
    "developer tool",
    "SaaS",
    "open source",
    "automation",
    "database",
    "kubernetes",
    "invoice",
    "analytics",
]

GITHUB_QUERIES = [
    "topic:devtools stars:>100",
    "topic:cli stars:>80",
    "topic:saas stars:>40",
    "topic:automation stars:>80",
    "topic:kubernetes stars:>80",
    "topic:testing stars:>60",
    "topic:rag OR ai-agent stars:>50",
    "topic:security stars:>80",
]

DEVTO_TAGS = [
    "devtools",
    "saas",
    "productivity",
    "opensource",
    "webdev",
    "ai",
    "kubernetes",
    "database",
]

SE_TAGS = [
    "docker",
    "kubernetes",
    "postgresql",
    "pytest",
    "github-actions",
    "playwright",
]


async def collect_snapshot(out_path: Path = SNAPSHOT_PATH) -> dict[str, int]:
    """Run M4 connectors strictly through M5 Tool Layer to build >= 1,500-card snapshot."""
    transport = httpx.ASGITransport(app=tools_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://m5-tools", timeout=30.0) as client:
        fetcher = M5FetchClient(
            tools_url="http://m5-tools",
            http_client=client,
            rate_limiter=SourceRateLimiter(
                {"hackernews": 0.02, "github": 6.5, "devto": 0.3, "stackexchange": 0.3}
            ),
            max_retries=2,
        )

        by_url: dict[str, IdeaCard] = {}
        by_name: set[str] = set()

        def _add(cards: list[IdeaCard]) -> None:
            for c in cards:
                u = c.url.strip().lower()
                n = " ".join(c.name.lower().split())
                if u not in by_url and n not in by_name:
                    by_url[u] = c
                    by_name.add(n)

        # 1. Hacker News (Firebase + Algolia)
        hn_cards, _ = await scout_hackernews(fetcher, query=None, limit=200)
        _add(hn_cards)
        for q in HN_QUERIES:
            c_list, _ = await scout_hackernews(fetcher, query=q, limit=50)
            _add(c_list)

        # 2. GitHub REST Search API (100 per call, 8 calls = up to 800)
        for q in GITHUB_QUERIES:
            c_list, _ = await scout_github(fetcher, query=q, limit=100)
            _add(c_list)

        # 3. Dev.to REST API (100 per tag, 8 tags = up to 800)
        for tag in DEVTO_TAGS:
            c_list, _ = await scout_devto(fetcher, query=tag, limit=100)
            _add(c_list)

        # 4. Stack Exchange API (100 per tag, 6 tags = up to 600)
        for tag in SE_TAGS:
            c_list, _ = await scout_stackexchange(fetcher, query=tag, limit=100)
            _add(c_list)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        cards = list(by_url.values())
        with out_path.open("w", encoding="utf-8") as fh:
            for c in cards:
                fh.write(c.model_dump_json() + "\n")

        counts: dict[str, int] = {"total": len(cards)}
        for c in cards:
            counts[c.source] = counts.get(c.source, 0) + 1
        return counts


if __name__ == "__main__":
    summary = asyncio.run(collect_snapshot())
    print(json.dumps(summary, indent=2))
