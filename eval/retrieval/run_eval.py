"""Evaluate M6 retrieval modes (vector, keyword, hybrid) on 25 hand-written queries."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from jobs.ingestion.ingest import DEFAULT_SNAPSHOT_PATH, load_snapshot_cards
from services.kb.src.embeddings import chunk_card_text
from services.kb.src.search import HybridRetriever

QUERIES_PATH = _REPO_ROOT / "eval" / "retrieval" / "queries.json"
BASELINE_PATH = _REPO_ROOT / "eval" / "retrieval" / "baseline.json"


def build_retriever_from_snapshot(snapshot_path: Path = DEFAULT_SNAPSHOT_PATH) -> HybridRetriever:
    cards = load_snapshot_cards(snapshot_path)
    retriever = HybridRetriever()
    chunk_records: list[dict[str, Any]] = []
    for card in cards:
        primary_niche = card.niche_tags[0] if card.niche_tags else "general-saas"
        for chunk_id, quote in chunk_card_text(card.id, card.text):
            chunk_records.append(
                {
                    "chunk_id": chunk_id,
                    "card_id": card.id,
                    "quote": quote,
                    "source": card.source,
                    "niche": primary_niche,
                    "niche_tags": card.niche_tags,
                    "url": card.url,
                    "published_at": card.published_at,
                    "retrieved_at": card.fetched_at,
                    "card_name": card.name,
                }
            )
    points = retriever.index_chunks(chunk_records)
    asyncio.run(retriever.vector_store.upsert_points(points))
    return retriever


async def evaluate_mode(
    retriever: HybridRetriever,
    queries: list[dict[str, Any]],
    mode: str,
    k: int = 5,
    rerank: bool = True,
) -> dict[str, float]:
    hits_at_k = 0
    precision_sum = 0.0
    mrr_sum = 0.0
    for q in queries:
        filters = q.get("filters") or {}
        items, _ = await retriever.search(
            query=q["query"],
            top_k=k,
            source=filters.get("source"),
            niche=filters.get("niche"),
            mode=mode,
            rerank=rerank,
        )
        retrieved_cards = [it.card_id for it in items]
        relevant = set(q["relevant_card_ids"])
        matched = sum(1 for cid in retrieved_cards if cid in relevant)
        if matched > 0:
            hits_at_k += 1
        precision_sum += matched / max(1, len(retrieved_cards))
        for rank, cid in enumerate(retrieved_cards, start=1):
            if cid in relevant:
                mrr_sum += 1.0 / rank
                break

    total = max(1, len(queries))
    return {
        f"recall_at_{k}": round(hits_at_k / total, 4),
        f"precision_at_{k}": round(precision_sum / total, 4),
        f"mrr_at_{k}": round(mrr_sum / total, 4),
        "queries": float(len(queries)),
    }


def run_all_modes() -> dict[str, Any]:
    queries = json.loads(QUERIES_PATH.read_text(encoding="utf-8"))
    retriever = build_retriever_from_snapshot()

    async def _eval() -> dict[str, Any]:
        return {
            "corpus_cards": len(load_snapshot_cards()),
            "corpus_chunks": len(retriever._chunks),
            "vector": await evaluate_mode(retriever, queries, "vector", k=5, rerank=False),
            "keyword": await evaluate_mode(retriever, queries, "keyword", k=5, rerank=False),
            "hybrid_no_rerank": await evaluate_mode(retriever, queries, "hybrid", k=5, rerank=False),
            "hybrid": await evaluate_mode(retriever, queries, "hybrid", k=5, rerank=True),
        }

    return asyncio.run(_eval())


if __name__ == "__main__":
    report = run_all_modes()
    print(json.dumps(report, indent=2))
