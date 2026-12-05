# ADR-001: Hybrid Search (BM25 + Dense Vector + RRF + Reranking) in M6

- **Date:** 2026-12-01 (updated 2026-12-05)
- **Owner:** Member 2 (Uswa)
- **Status:** Accepted
- **Affected Modules:** M6 (`services/kb/`), M6i (`jobs/ingestion/`), CI gate (`eval/retrieval/`)

## Context
The Knowledge Base holds >=1,500 short developer/startup IdeaCards from Hacker News, GitHub, and Dev.to. Queries mix exact project names (e.g., `Gitto`, `pezzo`, `Subtrace`, `RevylAI`) with conceptual problem descriptions (e.g., `tailing cluster pod logs across containers`, `visual algebra practice`).

## Options Considered
1. **Dense Vector Search only (cosine similarity):** Captures thematic synonyms across semantic groups (`kubernetes`, `observability`, `ci_testing`), but misses rare proper nouns and exact API identifiers when compressed into 256-dim embeddings (Recall@5 = **0.64**, Precision@5 = **0.128**, MRR@5 = **0.5067** on 25 evaluation queries).
2. **BM25 Keyword Search only:** Strong exact lexical match on normalized tokens after punctuation cleanup and light stemming (Recall@5 = **0.96**, Precision@5 = **0.232**, MRR@5 = **0.8933**), but brittle when no exact stem overlaps.
3. **Hybrid RRF without rerank:** Recall@5 = **0.96**, Precision@5 = **0.192**, MRR@5 = **0.7867**.
4. **Hybrid (BM25 + Qdrant/In-Memory Vector + RRF + Cross-Signal Rerank):** Fuses BM25 rank, vector rank, normalized scores, exact phrase/title bonus, and freshness decay while deduplicating at the `card_id` level (Recall@5 = **0.96**, Precision@5 = **0.192**, MRR@5 = **0.8933**, **+0.1066 MRR gain over raw RRF**).

## Decision
Use **Hybrid Retrieval with Weighted RRF + Cross-Signal Reranking** (`mode="hybrid"` default) backed by Qdrant (`QDRANT_COLLECTION` env) + Postgres metadata, and enforce a CI regression gate (`eval/retrieval/test_retrieval_gate.py`) against the measured baseline (`Recall@5 >= 0.96`, `Precision@5 >= 0.192`, `MRR@5 >= 0.8933`).

## Consequences
- **Trade-off:** Indexes must stay in sync across Postgres (`card_chunks`) and Qdrant (`VectorStore`); M6i uses deterministic SHA-1 chunk IDs (`card_xxxx#cN`) and repeatable upserts so re-runs never duplicate vectors.
- **Measurable Check:** Before/after runs on `eval/retrieval/queries.json` proved token punctuation normalization + hybrid fusion lifted Recall@5 from `0.80` -> `0.96` (+16pp) over early baselines while maintaining deterministic sub-10ms local retrieval.
