# AI Usage Log

| Date | Tool | What was asked | What we changed / verified | Why |
|------|------|----------------|---------------------------|-----|
| 2026-11-30 | Antigravity | Build M11 Verdict Engine with 4 gates, weighted scoring, sensitivity | Reviewed gate order, verified worked example (70.5 GO, what-if 73.5), rewrote 3 test assertions that had wrong arithmetic | Spec worked example must match exactly |
| 2026-12-01 | Antigravity | Build M2 Postgres schema + Alembic + Redis cache | Verified migration creates 10 tables in real Postgres, confirmed cache key includes pv/rv/wv versions | Guide §4.2 requires versioned cache keys |
| 2026-12-01 | Antigravity | Build M1 Web UI (Vite + React + TS) | Reviewed palette application (tabular-nums, no neon glow), tested login → profile → validate flow in browser | Spec §2 U1-U10 acceptance |
| 2026-12-02 | Antigravity | Build M9 scorers with rubric-driven LLM calls | Reviewed retry/fallback logic, added `MAX_EVIDENCE_PER_PROMPT=5` cap, verified 6/6 dimensions in live Ollama test | Timeout bug surfaced at 90s; fixed with parallel calls |
| 2026-12-02 | Antigravity | Build M12 Critic + injection filter | Verified regex pattern list against OWASP LLM Top 10 prompt-injection examples, confirmed 100KB truncation performance <100ms | Guide §5 "fetched text is data" |
| 2026-12-03 | Antigravity | Build M13 AgenticOps (trace/budget/eval/drift) | Reviewed budget rolling-window math, verified eval smoke test produces 4 behaviour test results | Guide §7 AgenticOps capabilities |
| 2026-12-03 | Antigravity | Build M3 Orchestrator state machine + SSE + validate workflow | Fixed race in event bus replay, verified live end-to-end (POST /validate → verdict in Postgres), added retry-on-timeout | Live test exposed 90s scorer timeout at first |
| 2026-12-04 | Antigravity | Build mock_kb dev-only service | Removed `mock-kb` from docker-compose after Uswa's real M6 merged; kept mock service for M3 tests only | Mock was dev-only; real M6 now handles /search |
| 2026-12-04 | Antigravity | Build remaining M1 gateway routes (proxy to M3) | Verified rate limit (4th validate call → 429), ownership checks (403 on other user's run), SSE passthrough Content-Type | All routes previously 501 |
| 2026-12-05 | Antigravity | Build k8s manifests for Member A's 7 services | Verified `kubectl apply --dry-run=client` → 15 resources OK, matched Uswa's label conventions from 04-deployments.yaml | Guide §6 "each member provides manifests for own modules" |
| 2026-12-05 | Antigravity | Build verdict tuning grid search | Reviewed false_positive_go prioritization logic (spec §10: GO-on-NO-GO worse than missed GO), verified before/after confusion matrices | Report needs before/after matrices |
