# M5 Tool Layer (`services/tools`)

Controlled internet gateway for Idea Validator. Under the cluster `NetworkPolicy`, M5 is the **only** pod allowed external internet egress.

## Capabilities
- `POST /fetch`: validates URL scheme and domain allow-list (`config/allowlist.yaml`), blocks private/loopback SSRF targets, enforces per-domain rate limits, checks `robots.txt`, caches responses (Redis with in-memory fallback), and sanitises fetched HTML/text against prompt injections.
- `GET /health` & `GET /ready`: liveness and readiness probes.
- `GET /metrics`: Prometheus metrics (`tools_fetch_requests_total`, `tools_blocked_domain_total`, `tools_robots_blocked_total`, `tools_injections_stripped_total`, `tools_cache_hits_total`).

## Run & Test
```bash
uvicorn services.tools.src.main:app --host 0.0.0.0 --port 8005 --reload
pytest services/tools -q
```
