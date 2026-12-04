# M6 Knowledge Base (RAG) (`services/kb`)

Hybrid retrieval service combining PostgreSQL metadata (`cards`, `card_sources`, `card_chunks`, `niches`, `niche_stats`, `ingestion_runs`) with Qdrant vector search, BM25 lexical scoring, Reciprocal Rank Fusion, and cross-signal reranking.

## Endpoints
- `POST /search` — hybrid search with `source`, `niche`, `date_from`, `date_to` filters returning `EvidenceItem[]` with `card_id#cN` citation IDs
- `POST /cards/upsert` — deduplicated card + chunk ingestion
- `GET /coverage` — source/niche counts and freshness check
- `GET /cards/{card_id}` — card details
- `GET /health`, `GET /ready`, `GET /metrics`

## Migrations & Tests
```bash
alembic -c services/kb/alembic.ini upgrade head
pytest services/kb -q
pytest eval/retrieval -q
```
