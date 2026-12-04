# ADR 004: JSONL Trace Files Instead of Database-Only Tracing

- **Title:** JSONL trace files instead of database-only tracing
- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Each validation run emits an ordered stream of agent steps (`TraceRecord`: tool calls, LLM calls, decisions, token counts, costs, latencies) that must support deterministic replay, debugging, and operational dashboards.

## Decision

Store trace records as append-only JSONL files under `traces/{run_id}.jsonl` AND mirror run summaries (`cost`, `latency_ms`, `status`) to `traces_index` in PostgreSQL for fast querying. The JSONL files are the source of truth for replay.

## Why

Replay requires the full ordered record stream; database row-by-row inserts under concurrent parallel scorers can interleave or lose strict ordering without heavy locking. Append-only JSONL writes are atomic for small payloads (`<8 KB` on POSIX; guarded by a per-`run_id` lock on Windows), require zero schema migrations for new debug fields, are easy to ship to Grafana Loki later, and can be inspected directly with `kubectl cp`. Meanwhile, `traces_index` provides fast SQL aggregation for dashboards.

## Cost

Doubles writes (JSONL append + `traces_index` summary update), which is negligible at our validation run volume.
