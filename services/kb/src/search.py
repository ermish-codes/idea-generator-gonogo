"""Hybrid search (BM25 + dense vector + RRF + reranking) for M6 Knowledge Base."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import structlog

from schemas.evidence import EvidenceItem

logger = structlog.get_logger("m6-kb-search")

_DEFAULT_MIN_SCORES: dict[str, float] = {
    "hybrid": 0.05,
    "vector": 0.15,
    "keyword": 0.01,
}
from services.kb.src.embeddings import embed_text, tokenize
from services.kb.src.vector_store import VectorStore


@dataclass
class IndexedChunk:
    chunk_id: str
    card_id: str
    quote: str
    source: str
    niche: str
    niche_tags: list[str]
    url: str
    published_at: date | None
    retrieved_at: date
    card_name: str
    tokens: list[str]
    term_freqs: Counter[str]


_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how",
        "in", "is", "it", "of", "on", "or", "that", "the", "to", "with",
    }
)


class HybridRetriever:
    """In-sync BM25 + Vector + RRF + Cross-Signal Reranker over KB chunks."""

    def __init__(self, vector_store: VectorStore | None = None) -> None:
        self.vector_store = vector_store or VectorStore()
        self._chunks: dict[str, IndexedChunk] = {}
        self._doc_freq: Counter[str] = Counter()
        self._avg_dl: float = 1.0

    def reset(self) -> None:
        self._chunks.clear()
        self._doc_freq.clear()
        self._avg_dl = 1.0
        self.vector_store._memory.clear()

    def index_chunks(self, records: list[dict[str, Any]]) -> list[tuple[str, list[float], dict[str, Any]]]:
        """Add or replace chunk records in BM25 index and compute vectors for VectorStore."""
        points: list[tuple[str, list[float], dict[str, Any]]] = []
        for rec in records:
            chunk_id = str(rec["chunk_id"])
            if chunk_id in self._chunks:
                old = self._chunks[chunk_id]
                for term in set(old.tokens):
                    self._doc_freq[term] = max(0, self._doc_freq[term] - 1)

            searchable = f"{rec.get('card_name', '')} {rec['quote']} {' '.join(rec.get('niche_tags') or [])}"
            tokens = tokenize(searchable)
            tf = Counter(tokens)
            for term in set(tokens):
                self._doc_freq[term] += 1

            raw_pub = rec.get("published_at")
            pub_at: date | None = None
            if isinstance(raw_pub, date):
                pub_at = raw_pub
            elif isinstance(raw_pub, str) and raw_pub:
                pub_at = date.fromisoformat(raw_pub)

            raw_ret = rec.get("retrieved_at")
            if isinstance(raw_ret, date):
                ret_at = raw_ret
            elif isinstance(raw_ret, str) and raw_ret:
                ret_at = date.fromisoformat(raw_ret)
            else:
                ret_at = datetime.now(UTC).date()

            self._chunks[chunk_id] = IndexedChunk(
                chunk_id=chunk_id,
                card_id=str(rec["card_id"]),
                quote=str(rec["quote"]),
                source=str(rec["source"]),
                niche=str(rec.get("niche") or "general-saas"),
                niche_tags=list(rec.get("niche_tags") or []),
                url=str(rec["url"]),
                published_at=pub_at,
                retrieved_at=ret_at,
                card_name=str(rec.get("card_name") or ""),
                tokens=tokens,
                term_freqs=tf,
            )

            vec = embed_text(searchable)
            payload = {
                "card_id": str(rec["card_id"]),
                "quote": str(rec["quote"]),
                "source": str(rec["source"]),
                "niche": str(rec.get("niche") or "general-saas"),
                "niche_tags": list(rec.get("niche_tags") or []),
                "url": str(rec["url"]),
                "published_at": pub_at.isoformat() if pub_at else None,
                "retrieved_at": ret_at.isoformat(),
                "card_name": str(rec.get("card_name") or ""),
            }
            points.append((chunk_id, vec, payload))

        if self._chunks:
            self._avg_dl = sum(len(c.tokens) for c in self._chunks.values()) / len(self._chunks)
            self._avg_dl = max(1.0, self._avg_dl)
        return points

    def _matches_filters(
        self,
        chunk: IndexedChunk,
        source: str | None,
        niche: str | None,
        date_from: date | None,
        date_to: date | None,
    ) -> bool:
        if source and chunk.source.lower() != source.lower():
            return False
        if niche:
            n_low = niche.lower()
            if chunk.niche.lower() != n_low and n_low not in [t.lower() for t in chunk.niche_tags]:
                return False
        ref_date = chunk.published_at or chunk.retrieved_at
        if date_from and ref_date < date_from:
            return False
        return not (date_to and ref_date > date_to)

    def _bm25_scores(
        self,
        query_tokens: list[str],
        candidates: list[IndexedChunk],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> dict[str, float]:
        n_docs = max(1, len(self._chunks))
        scores: dict[str, float] = {}
        unique_q = list(dict.fromkeys(query_tokens))
        for ch in candidates:
            dl = max(1, len(ch.tokens))
            total = 0.0
            for term in unique_q:
                tf = ch.term_freqs.get(term, 0)
                if tf == 0:
                    continue
                df = self._doc_freq.get(term, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = tf + k1 * (1.0 - b + b * (dl / self._avg_dl))
                total += idf * (tf * (k1 + 1.0)) / denom
            if total > 0.0:
                scores[ch.chunk_id] = total
        return scores

    def _rerank_bonus(self, query: str, query_tokens: list[str], chunk: IndexedChunk) -> float:
        q_low = query.lower().strip()
        hay = f"{chunk.card_name} {chunk.quote}".lower()
        bonus = 0.0
        if len(q_low) >= 4 and q_low in hay:
            bonus += 0.25
        content_tokens = [t for t in set(query_tokens) if t not in _STOPWORDS]
        if chunk.card_name and any(tok in chunk.card_name.lower() for tok in content_tokens):
            bonus += 0.10
        if content_tokens:
            matched = sum(1 for t in content_tokens if t in chunk.term_freqs)
            bonus += 0.15 * (matched / len(content_tokens))
        if chunk.published_at:
            age_days = max(0, (datetime.now(UTC).date() - chunk.published_at).days)
            bonus += max(0.0, 0.04 * (1.0 - min(age_days, 730) / 730.0))
        return bonus

    async def search(
        self,
        query: str,
        top_k: int = 10,
        source: str | None = None,
        niche: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        mode: str = "hybrid",
        rerank: bool = True,
        min_score: float | None = None,
    ) -> tuple[list[EvidenceItem], list[float]]:
        """Run hybrid (BM25 + vector + RRF + rerank), vector-only, or keyword-only search."""
        query_tokens = tokenize(query)
        if not query_tokens and mode in ("hybrid", "keyword"):
            logger.info("search_rejected", reason="no_query_tokens", query=query, mode=mode)
            return [], []

        filtered = [
            c
            for c in self._chunks.values()
            if self._matches_filters(c, source, niche, date_from, date_to)
        ]
        if not filtered:
            logger.info("search_rejected", reason="no_filtered_chunks", query=query, mode=mode)
            return [], []

        bm25_map = self._bm25_scores(query_tokens, filtered) if mode in ("hybrid", "keyword") else {}
        bm25_ranked = sorted(bm25_map.items(), key=lambda x: x[1], reverse=True)
        bm25_rank = {cid: idx + 1 for idx, (cid, _) in enumerate(bm25_ranked)}

        vec_rank: dict[str, int] = {}
        vec_sim: dict[str, float] = {}
        if mode in ("hybrid", "vector"):
            q_vec = embed_text(query)
            vhits = await self.vector_store.search(
                q_vec,
                limit=max(top_k * 20, 150),
                source=source,
                niche=niche,
            )
            valid_ids = {c.chunk_id for c in filtered}
            filtered_hits = [h for h in vhits if h.chunk_id in valid_ids and h.score >= 0.15]
            for idx, h in enumerate(filtered_hits):
                vec_rank[h.chunk_id] = idx + 1
                vec_sim[h.chunk_id] = max(0.0, h.score)

        max_bm25 = max(bm25_map.values(), default=1.0) or 1.0
        max_vec = max(vec_sim.values(), default=1.0) or 1.0
        scored: list[tuple[str, float]] = []
        candidate_ids = set(bm25_rank) | set(vec_rank)
        if not candidate_ids:
            logger.info("search_rejected", reason="no_candidates", query=query, mode=mode)
            return [], []

        for cid in candidate_ids:
            chunk = self._chunks[cid]
            score = 0.0
            if mode == "keyword":
                score = bm25_map.get(cid, 0.0)
            elif mode == "vector":
                score = vec_sim.get(cid, 0.0)
            else:
                rrf = 0.0
                if cid in bm25_rank:
                    rrf += 1.55 / (25.0 + bm25_rank[cid])
                if cid in vec_rank:
                    rrf += 0.65 / (60.0 + vec_rank[cid])
                if rerank:
                    norm_bm25 = bm25_map.get(cid, 0.0) / max_bm25
                    norm_vec = vec_sim.get(cid, 0.0) / max_vec
                    score = (
                        (rrf * 18.0)
                        + (0.60 * norm_bm25)
                        + (0.12 * norm_vec)
                        + self._rerank_bonus(query, query_tokens, chunk)
                    )
                else:
                    score = rrf * 18.0
            scored.append((cid, score))

        effective_min = _DEFAULT_MIN_SCORES.get(mode, 0.05) if min_score is None else min_score
        above_threshold = [(cid, sc) for cid, sc in scored if sc >= effective_min]
        rejected_count = len(scored) - len(above_threshold)
        if rejected_count > 0:
            logger.debug(
                "search_candidates_filtered",
                reason="below_min_score",
                query=query,
                mode=mode,
                min_score=effective_min,
                rejected_count=rejected_count,
                kept_count=len(above_threshold),
            )
        if not above_threshold:
            logger.info(
                "search_rejected",
                reason="all_below_min_score",
                query=query,
                mode=mode,
                min_score=effective_min,
            )
            return [], []

        scored = above_threshold
        scored.sort(key=lambda x: x[1], reverse=True)

        # Deduplicate by card_id in top_k? Keep best chunk per card first, then remaining if needed
        chosen: list[tuple[str, float]] = []
        seen_cards: set[str] = set()
        for cid, sc in scored:
            card_id = self._chunks[cid].card_id
            if card_id not in seen_cards:
                chosen.append((cid, sc))
                seen_cards.add(card_id)
                if len(chosen) >= top_k:
                    break
        if len(chosen) < top_k:
            chosen_ids = {c[0] for c in chosen}
            for cid, sc in scored:
                if cid not in chosen_ids:
                    chosen.append((cid, sc))
                    if len(chosen) >= top_k:
                        break

        items: list[EvidenceItem] = []
        out_scores: list[float] = []
        for cid, sc in chosen[:top_k]:
            ch = self._chunks[cid]
            items.append(
                EvidenceItem(
                    evidence_id=ch.chunk_id,
                    card_id=ch.card_id,
                    quote=ch.quote,
                    source=ch.source,
                    url=ch.url,
                    retrieved_at=ch.retrieved_at,
                )
            )
            out_scores.append(round(float(sc), 4))
        return items, out_scores
