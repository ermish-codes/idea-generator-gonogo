"""M6i Ingestion job: dedupe, chunk (keeping card_id), embed, and index into M6 KB.

Supports `--mode snapshot` (offline/CI/k8s seed) and `--mode live` (via M4 + M5).
Repeatable without creating duplicate cards.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

import httpx
import structlog

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.idea_card import IdeaCard
from services.kb.src.db import get_session_factory, init_kb_tables
from services.kb.src.main import upsert_cards_into_kb

logger = structlog.get_logger("m6i-ingestion")

DEFAULT_SNAPSHOT_PATH = _REPO_ROOT / "data" / "snapshot" / "cards_snapshot.jsonl"


def load_snapshot_cards(snapshot_path: Path = DEFAULT_SNAPSHOT_PATH) -> list[IdeaCard]:
    """Load and validate IdeaCards from a JSONL snapshot, deduplicating by URL and normalized name."""
    if not snapshot_path.is_file():
        raise FileNotFoundError(f"Snapshot file not found: {snapshot_path}")

    seen_urls: set[str] = set()
    seen_names: set[str] = set()
    cards: list[IdeaCard] = []
    with snapshot_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            raw = line.strip()
            if not raw:
                continue
            card = IdeaCard.model_validate_json(raw)
            norm_url = card.url.strip().lower()
            norm_name = " ".join(card.name.lower().split())
            if norm_url in seen_urls or norm_name in seen_names:
                continue
            seen_urls.add(norm_url)
            seen_names.add(norm_name)
            cards.append(card)
    return cards


async def fetch_live_cards_from_scouts(
    scouts_url: str,
    sources: list[str],
    limit_per_source: int = 50,
) -> list[IdeaCard]:
    """Fetch cards from M4 Scouts HTTP service (which routes through M5)."""
    collected: list[IdeaCard] = []
    async with httpx.AsyncClient(timeout=60.0) as client:
        for src in sources:
            resp = await client.post(
                f"{scouts_url.rstrip('/')}/scout",
                json={"source": src, "limit": limit_per_source},
            )
            resp.raise_for_status()
            payload = resp.json()
            for item in payload.get("cards") or []:
                collected.append(IdeaCard.model_validate(item))
    return collected


async def ingest_cards(
    cards: list[IdeaCard],
    source_label: str = "snapshot",
    kb_url: str | None = None,
    batch_size: int = 200,
) -> tuple[int, int]:
    """Upsert cards either via M6 HTTP `/cards/upsert` or directly into KB DB+VectorStore."""
    total_added = 0
    total_dropped = 0
    run_prefix = f"ing_{uuid.uuid4().hex[:8]}"

    if kb_url:
        async with httpx.AsyncClient(timeout=60.0) as client:
            for idx in range(0, len(cards), batch_size):
                batch = cards[idx : idx + batch_size]
                resp = await client.post(
                    f"{kb_url.rstrip('/')}/cards/upsert",
                    json={
                        "cards": [c.model_dump(mode="json") for c in batch],
                        "run_id": f"{run_prefix}_{idx}",
                        "source": source_label,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                total_added += int(body["added"])
                total_dropped += int(body["dropped"])
        return total_added, total_dropped

    await init_kb_tables()
    factory = get_session_factory()
    async with factory() as session:
        for idx in range(0, len(cards), batch_size):
            batch = cards[idx : idx + batch_size]
            res = await upsert_cards_into_kb(
                cards=batch,
                session=session,
                run_id=f"{run_prefix}_{idx}",
                source_label=source_label,
            )
            total_added += res.added
            total_dropped += res.dropped
        await session.commit()
    return total_added, total_dropped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M6i KB Ingestion Job")
    parser.add_argument("--mode", choices=("snapshot", "live"), default="snapshot")
    parser.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT_PATH))
    parser.add_argument("--kb-url", default=os.getenv("KB_SERVICE_URL", ""))
    parser.add_argument("--scouts-url", default=os.getenv("SCOUTS_SERVICE_URL", "http://localhost:8004"))
    parser.add_argument("--limit", type=int, default=50)
    args = parser.parse_args(argv)

    if args.mode == "snapshot":
        cards = load_snapshot_cards(Path(args.snapshot))
        added, dropped = asyncio.run(
            ingest_cards(cards, source_label="snapshot", kb_url=args.kb_url or None)
        )
    else:
        cards = asyncio.run(
            fetch_live_cards_from_scouts(
                args.scouts_url,
                sources=["hackernews", "github", "devto"],
                limit_per_source=args.limit,
            )
        )
        added, dropped = asyncio.run(
            ingest_cards(cards, source_label="live", kb_url=args.kb_url or None)
        )

    print(json.dumps({"mode": args.mode, "total_input": len(cards), "added": added, "dropped": dropped}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
