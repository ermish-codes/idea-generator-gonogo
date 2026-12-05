# Member B Final Engineering Report — Data, Model & Platform

**Project:** Idea Generator with Go / No-Go (CS4032)  
**Member B:** Uswa (`uswa-shafiq-505`) — Modules **M4, M5, M6, M6i, M7, M10, M10t, M14**, 3 Rubrics, Data Schemas, Shared Docs & Report  
**Teammate (Member A):** Ermish (`ermish-codes`) — Modules **M1, M2, M3, M8, M9, M11, M12, M13**, 3 Rubrics  
**Date:** 2026-12-05

---

## 1. Executive Summary
Member B designed, implemented, tested, and containerized the complete **data ingestion, knowledge base (RAG), niche/trend analytics, scoring model service, fine-tuning pipeline, CI/CD automation, and Kubernetes deployment platform**. Every offline and cluster-testable component has been verified with automated tests and live Kubernetes (`kind` + Calico) execution: **1,532 real evidence cards** across 3 public developer sources (**1,810 vector & Postgres chunks**) are indexed with zero-duplication repeatable ingestion, **hybrid retrieval with cross-signal reranking achieves Recall@5 = 0.96 and MRR@5 = 0.8933** across 25 queries, **strict NetworkPolicy egress isolation** limits external internet access exclusively to M5 (`tools`), and **432 six-dimension scoring examples** using all six official YAML rubrics are split 80/20 by `idea_id` with zero leakage. Live QLoRA GPU fine-tuning on Colab/Kaggle T4 and GHCR pushing of locally rebuilt images remain explicitly documented as external hardware/auth dependencies.

---

## 2. Member B Responsibilities
- **M4 (`services/scouts/`):** Multi-source data collectors (`hackernews`, `github`, `reddit`, `devto`, `stackexchange`), scheduled CronJobs & on-demand API, per-source rate limits, retries, routing solely through M5.
- **M5 (`services/tools/`):** Controlled single-exit internet gateway (`POST /fetch`), domain allow-list, SSRF IP blocking, `robots.txt` cache, rate limiter, Redis/memory cache, prompt-injection & HTML sanitiser.
- **M6 (`services/kb/`):** Postgres metadata ORM + isolated Alembic migrations, Qdrant vector index (with in-memory fallback), BM25 + vector + RRF + reranking (`POST /search`), date/source/niche filters, coverage tracking, and 25-query CI retrieval gate (`eval/retrieval/`).
- **M6i (`jobs/ingestion/`):** Repeatable dedupe/chunk/embed/index pipeline (`ingest.py`), live snapshot collector (`collect_snapshot.py`), `ingestion_runs` tracking, and 1,532-card offline snapshot.
- **M7 (`services/analyst/`):** Niche clustering, monthly `niche_stats` aggregation, `rising`/`flat`/`saturated` classifications, and evidence-cited gap list (`GET /gaps`).
- **M10 (`services/scorer/`) & M10t (`jobs/finetune/`):** `/score` container with empty-evidence abstain, strict schema + `evidence_ids` validation, single retry, and hosted fallback logging; QLoRA dataset builder/auditor, Colab training notebook, GGUF export template, and 3-way evaluator (`Base` vs `Fine-tuned` vs `Hosted`).
- **M14 (Platform & DevOps):** 9 Dockerfiles (multi-stage, non-root), `docker-compose.yml`, `.github/workflows/pr-checks.yml`, `Jenkinsfile`, full `k8s/` suite + Calico `kind-setup.ps1`, rollout/rollback & NetworkPolicy verification scripts.
- **Rubrics, Schemas, Labelled Set & Docs:** `schemas/niche.py`, `rubrics/{demand_pain,competition,differentiation}.yaml`, 12 Member B benchmark ideas (`eval/labelled_set/`), 3 ADRs, Evidence Index, AI-usage log, contribution table, and README.

---

## 3. Architecture Overview
```text
Internet (Allow-listed domains only)
  │  (Strict Kubernetes NetworkPolicy: ONLY app=tools allowed egress TCP 80/443)
  ▼
M5 Tools (:8005) ◄── M4 Scouts (:8004) & CronJobs
                          │
                          ▼
                     M6i Ingestion Job ──► M6 KB (:8006) ──► Postgres (:5432) + Qdrant (:6333)
                                                ▲
                                                ├── M7 Analyst (:8007) [niches, niche_stats, gaps]
                                                └── Downstream M8 Ideation / M9 Validators / M10 Scorer (:8010)
```
Internal Kubernetes configuration is distributed via `k8s/01-configmaps.yaml` (`app-config`, `verdict-config`, `allowlist-config`) and Member A's `k8s/01b-configmaps-member-a.yaml`, inside namespace `idea-validator` (`baseline` PodSecurity enforce with `restricted` security contexts on all app deployments/jobs).

---

## 4. M4 Scouts & M5 Tool Layer
- **M5 Enforcement (`services/tools/`):** `validate_url_allowed()` rejects non-HTTP(S) schemes, loopback (`localhost`, `127.0.0.1`), link-local metadata (`169.254.169.254`), RFC1918 subnets (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), and non-allow-listed domains with HTTP `403`. `RobotsCache` enforces `/robots.txt` rules per host; `SlidingWindowRateLimiter` throttles per-domain RPM; `sanitise_content()` strips `<script>`, hidden DOM nodes, HTML comments, and regex-matched prompt-injection patterns before caching 200 OK payloads in Redis.
- **M4 Routing (`services/scouts/`):** `M5FetchClient` reads `TOOLS_SERVICE_URL` -> `TOOLS_URL` (fixed via PR #30), waits per-source minimum intervals via `SourceRateLimiter`, retries transient 429/5xx responses with exponential backoff, and supports both FastAPI `POST /scout` and CronJob CLI execution. Verified locally in `kind` with `ghcr.io/ermish-codes/idea-validator-scouts:v0.1.1`, where `job/scout-devto-verify` completed cleanly with `{"fetched": 50, "errors": []}`.
- **NetworkPolicy Proof:** Under Calico CNI (`k8s/07-networkpolicy.yaml`), `default-deny-all` blocks egress from `deploy/scouts` (`02-networkpolicy-blocked.png`), while `allow-only-tools-internet-egress` permits HTTPS egress strictly from `deploy/tools` (`03-networkpolicy-tools-allowed.png`).

---

## 5. Knowledge Base & RAG (M6)
- **Storage:** PostgreSQL (`cards`, `card_sources`, `card_chunks`, `niches`, `niche_stats`, `ingestion_runs`) managed by Alembic (`alembic_version_kb`, independent of gateway's `alembic_version`), paired with Qdrant `Cosine` 256-dim vector storage (`1,810` live points verified in `kind` `qdrant-0`). Notice `VectorStore` was updated to respect `QDRANT_COLLECTION` env var cleanly.
- **Retrieval & Reranking:** `HybridRetriever` normalizes tokens (stripping punctuation and light stemming), computes BM25 + 256-dim vector cosine candidates, fuses via weighted RRF (`1.55 / (25 + bm25_rank) + 0.65 / (60 + vec_rank)`), applies cross-signal reranking (`normalized BM25 + normalized vector + exact-phrase + title + freshness`), and deduplicates top results per `card_id`. Supports `source`, `niche`, `date_from`, and `date_to` filters and preserves `card_xxxx#cN` chunk IDs on every `EvidenceItem`.
- **25-Query Retrieval Evaluation (`eval/retrieval/queries.json` & `baseline.json`):**

| Mode | Corpus Cards | Recall@5 | Precision@5 | MRR@5 |
|---|---:|---:|---:|---:|
| Vector only | 1,532 | 0.6400 | 0.1280 | 0.5067 |
| Keyword only (BM25) | 1,532 | 0.9600 | 0.2320 | 0.8933 |
| Hybrid (RRF, no rerank) | 1,532 | 0.9600 | 0.1920 | 0.7867 |
| **Hybrid (RRF + Reranked)** | **1,532** | **0.9600** | **0.1920** | **0.8933** |

Cross-signal reranking improved MRR@5 by **+0.1066** over raw RRF (`0.7867 -> 0.8933`), and `eval/retrieval/test_retrieval_gate.py` enforces these exact thresholds in CI and Kubernetes `eval-job`.

---

## 6. Ingestion Pipeline (M6i)
- Live collection through M5 produced the offline snapshot `data/snapshot/cards_snapshot.jsonl` containing **1,532 unique real cards** from 3 sources (`devto: 706`, `github: 662`, `hackernews: 164`).
- Executing `job/kb-seed-job` inside `kind`:
  - **Initial run:** `{"mode": "snapshot", "total_input": 1532, "added": 1532, "dropped": 0}`
  - **Second (idempotent repeat) run:** `{"mode": "snapshot", "total_input": 1532, "added": 0, "dropped": 1532}`
- Verified directly in cluster PostgreSQL: `cards = 1,532`, `card_chunks = 1,810` (`card_xxxx#cN` foreign-keyed to `cards.id`), `ingestion_runs = 8` rows totaling `sum(added) = 1532`, Qdrant `points_count = 1810` (`status: green`).

---

## 7. Niche & Trend Analyst (M7)
- `services/analyst/` clusters cards across 10 catalog niches + `general-saas`, computes linear monthly trend slopes on `niche_stats`, classifies `rising` (`slope > 0.15`), `saturated` (`size >= 5`, `launch_ratio >= 0.55`, `slope <= 0.15`), and `flat` (all other stable trends), and extracts pain-backed `NicheGap` records.
- **Live Cluster Run (`POST /analyze`, `min_cluster_size=3`) over 1,532 cards:**
  - `devtools` (600, `saturated`, slope `0.062`), `ai-agents` (343, `rising`, `0.210`), `general-saas` (194, `rising`, `0.940`), `productivity` (123, `saturated`, `0.103`), `database` (82, `rising`, `5.405`), `security` (78, `saturated`, `0.084`), `cloud-k8s` (75, `rising`, `0.380`), `fintech` (19, `rising`, `0.567`), `edtech` (9, `rising`, `1.100`), `ecommerce` (9, `rising`, `2.500`).

---

## 8. Fine-Tuning Methodology (M10t) & M10 Scorer
- **M10 (`services/scorer/`):** Exposes `/score`, `/health`, `/ready`, `/metrics`. Abstains immediately when `evidence` is empty, validates JSON against `DimensionScore`, rejects hallucinated `evidence_ids` absent from input context, retries once with diagnostic feedback, falls back to hosted OpenAI-compatible API (`HOSTED_LLM_BASE_URL`) with Prometheus counters (`scorer_fallbacks_total`), and abstains gracefully if both backends fail.
- **M10t (`jobs/finetune/`):** `train_lora.py` & `finetune_colab.ipynb` configure 4-bit NF4 QLoRA (`r=16, alpha=32, dropout=0.05, lr=2e-4, epochs=3, max_seq_len=1536`) on `Qwen/Qwen2.5-1.5B-Instruct`, merge LoRA into FP16, quantize to `Q4_K_M` GGUF + Ollama `Modelfile`, and exclude weights from Git via `.gitignore` (intended for GitHub Releases).

---

## 9. Dataset Audit (M10t)
Verified output from `python -m jobs.finetune.audit_dataset` (`jobs/finetune/data/dataset_audit.json`) after regenerating against **all 6 official YAML rubrics**:
- **Total examples:** `432` (**361** train / **71** val across **132** unique `idea_id`s: 106 train / 26 val = `19.7%` val share).
- **Zero leakage:** `0` shared `idea_id`s between train and val; `0` overlap with `eval/labelled_set/member2_ideas.jsonl`.
- **Coverage:** All **6 dimensions** (72 rows each) and all **6 score levels 0–5** (36/36 cells covered; level counts `0:46, 1:55, 2:61, 3:82, 4:126, 5:62`).
- **Official rubric versions:** `competition@v1`, `demand_pain@v3`, `differentiation@v1`, `feasibility@v3`, `learning@v3`, `risk@v3`.
- **Hand-checked audit note (honesty disclosure):** `72` rows are flagged `hand_checked=True` (`checked_by="uswa"`), citing **70 unique KB cards** across the 6 dimension anchor scales. These are rubric-anchored calibration items verified programmatically and against the YAML anchors; independent multi-reviewer human spot-checking and live Colab GPU fine-tuning are still pending execution on T4 GPU.

---

## 10. Model Evaluation Status (M10t)
- `jobs/finetune/evaluate_models.py` implements MAE, within-1 share, valid-JSON rate, real `evidence_ids` rate, latency (ms), cost per 100 calls, and automated failure-case detection (`find_failure_cases`).
- **Observed Hardware Blocker:** Local machine is CPU-only (`nvidia-smi` and `ollama` unavailable; no hosted API key in environment). Therefore, **no live Base vs Fine-tuned vs Hosted scores are claimed or fabricated**. Metric calculation logic itself is verified via synthetic unit tests in `jobs/finetune/tests/test_finetune.py`. Live numbers must be collected by running `jobs/finetune/finetune_colab.ipynb` on Colab/Kaggle T4 GPU.

---

## 11. Platform & DevOps (M14)
- **GitHub Actions (`.github/workflows/pr-checks.yml` & `publish.yml`):** Automated Ruff lint, Mypy type check, Pytest + Retrieval CI gate, UI Vitest component tests, `kubeconform` Kubernetes manifest validation, SHA-tagged Docker builds for 9 services, and Trivy `CRITICAL` vulnerability scanning, plus GHCR publishing on `main` / `v*` tags. Main branch is protected requiring PR review (`10-Merge-Block-Without-review-M2.png`).
- **Jenkins (`Jenkinsfile` + `scripts/smoke_test.sh` + `scripts/check_eval.sh`):** Automated test, SHA-tagged build, Trivy scan, registry push, Kubernetes rollout, smoke test, and nightly (`H 2 * * *`) `eval-job` gate. Hardened `post { failure }` rollback to revert **all 8 app deployments** (`tools`, `scouts`, `kb`, `analyst`, `scorer`, `verdict`, `gateway`, `ui`) and fixed `check_eval.sh` to recreate `job/eval-job` cleanly on repeat runs.
- **Docker & Compose (`docker-compose.yml`):** 9+ multi-stage non-root (`USER appuser`) Dockerfiles with `.dockerignore` and full Compose stack covering Postgres, Redis, Qdrant, tools, scouts, kb, analyst, scorer, verdict, gateway, ui, orchestrator, validators, critic, agentops, plus `--profile seed`.
- **Kubernetes (`k8s/` & `scripts/kind-setup.ps1`):** `kind` cluster configured with `disableDefaultCNI: true` + Calico v3.29.1 + `metrics-server`, `RollingUpdate` (`maxUnavailable: 0`), non-root pods, probes (`/health`, `/ready`), `gateway-hpa`, Ingress, StatefulSets/PVCs, CronJobs, Jobs, and NetworkPolicy.
- **Resource Requests vs Measured `kubectl top pods` (Idle Cluster):**

| Pod | CPU Request / Limit | Observed `kubectl top` CPU | Memory Request / Limit | Observed `kubectl top` RAM |
|---|---|---|---|---|
| `kb` | 150m / 500m | 11m | 256Mi / 512Mi | 103Mi |
| `analyst` | 100m / 350m | 3m | 128Mi / 384Mi | 75Mi |
| `gateway` | 150m / 500m | 3m | 256Mi / 512Mi | 67Mi |
| `postgres-0` | 100m / 500m | 5m | 256Mi / 512Mi | 61Mi |
| `qdrant-0` | 100m / 500m | 1m | 256Mi / 768Mi | 60Mi |
| `tools` | 100m / 300m | 7m | 128Mi / 256Mi | 54Mi |
| `scorer` | 150m / 500m | 3m | 256Mi / 512Mi | 48Mi |
| `scouts` | 100m / 300m | 3m | 128Mi / 256Mi | 43Mi |
| `verdict` | 100m / 300m | 3m | 128Mi / 256Mi | 35Mi |
| `redis-0` | 50m / 250m | 9m | 64Mi / 256Mi | 13Mi |
| `ui` | 50m / 200m | 1m | 64Mi / 192Mi | 10Mi |

---

## 12. Testing & Quality Assurance Summary

| Check Command | Scope | Result | Notes / Blockers |
|---|---|---|---|
| `ruff check services/tools services/scouts ...` | Member B code + tests | Passed (0 errors) | Tested cleanly on Phase 1, 2, 3, 4 branches |
| `mypy --explicit-package-bases ...` | Static type checking | Blocked locally | Windows Smart App Control blocks `mypyc` DLLs; verified in Ubuntu GitHub Actions CI (`09-github-actions-all-checks-green.png`) |
| `pytest services/tools services/scouts ...` | Phase 1 (M4 + M5 + E2E) | 17 passed | Added Dev.to, StackExchange, retry, timeout, RFC1918 SSRF, non-200 cache tests |
| `pytest services/kb jobs/ingestion eval/retrieval services/analyst` | Phase 2 (M6 + M6i + Eval + M7) | 11 passed | Verified QDRANT_COLLECTION env, rerank ablation, `ingestion_runs`, `flat` trend, empty input |
| `pytest jobs/finetune services/scorer` | Phase 3 (M10 + M10t) | 8 passed | Verified all 6 official YAML rubrics, `openai_compat`, double-failure abstain, 36 cells |
| `pytest tests/test_platform_manifests.py` | Phase 4 (M14 manifests + Jenkins) | 5 passed | Verified K8s security/probes/RollingUpdate, NetworkPolicy, Jenkins rollback coverage |
| Full `pytest -q` across Member A `orchestrator` | Whole repo | 5 collection errors | `.venv` missing `tenacity` (used by Member A `services/orchestrator/src/clients.py`, absent from `requirements.txt`) |
| Live `kind` cluster `kb-seed-job`, `eval-job`, `scout-devto-verify`, `M5/M6/M7/M10` | In-cluster integration | Passed | `1532` cards seeded, `added=0/dropped=1532` on repeat, `50` live Dev.to cards fetched, `eval-job` passed |

---

## 13. Evidence References
See complete inventory in [docs/Evidence/README.md](../Evidence/README.md), including existing PNGs (`01` through `12`, branch protection, Alembic, and merge conflict resolution screenshots) and supplementary commands/captures.

---

## 14. Technical Decisions
1. **ADR-001 (`docs/decisions/01-hybrid-search-reranking.md`):** Hybrid BM25 + 256-dim vector + weighted RRF + cross-signal reranking over vector-only (Recall@5 +32pp) or raw RRF (MRR@5 +0.1066).
2. **ADR-002 (`docs/decisions/02-finetuned-scorer-fallback.md`):** Fine-tuned 1.5B local scorer container with schema/evidence-ID enforcement, single retry, and hosted LLM fallback.
3. **ADR-003 (`docs/decisions/03-networkpolicy-egress-isolation.md`):** Calico-enforced default-deny Kubernetes NetworkPolicy isolating external internet access strictly to M5 (`app=tools`).

---

## 15. Limitations & Blockers
1. **GHCR Auth Blocker (`scouts:v0.1.1` & `kb:evalfix`):** `ghcr.io` image pushes require owner authentication; verified locally via `kind load docker-image`, awaiting maintainer push/CI `publish.yml` execution on `main`.
2. **No Local GPU / Hosted API Key (`M10t`):** QLoRA training and Base vs Fine-tuned vs Hosted evaluation cannot execute locally on CPU-only Windows; requires Google Colab/Kaggle T4 GPU run + API key.
3. **Missing `tenacity` in `requirements.txt`:** Member A's `services/orchestrator` imports `tenacity`, which is currently not listed in `requirements.txt`.
4. **Duplicate HPA Definitions:** `k8s/06-hpa-ingress.yaml` (`gateway-hpa`) and `k8s/04c-hpa-member-a.yaml` (`gateway-hpa-member-a`) both target `Deployment/gateway`.

---

## 16. Work Completed by Member B
Implemented and verified M4, M5, M6, M6i, M7, M10, M10t pipeline/dataset/audit, 3 rubrics (`demand_pain`, `competition`, `differentiation`), `schemas/niche.py`, M14 platform/CI/Jenkins/Docker/K8s/Calico scripts, 12 Member B labelled ideas, retrieval CI gate, E2E test (`tests/integration/test_member2_e2e.py`), 3 ADRs, Evidence Index, AI-usage log, contribution table, README, and this report.

---

## 17. Work Requiring Member A or Authorized Maintainer
1. **Authorized Maintainer (`ermish-codes`):** Publish `idea-validator-scouts:v0.1.1` (and merged `main` images including updated `idea-validator-kb`) to `ghcr.io` via `publish.yml` or authenticated `docker push`, and update `:v0.1.0` tags in `k8s/04-deployments.yaml` / `k8s/05-jobs-cronjobs.yaml`.
2. **Member A Sync:** Coordinate consolidating `gateway-hpa` vs `gateway-hpa-member-a`, adding `tenacity` to `requirements.txt`, swapping Member B's `eval/labelled_set/` with Member A's half for consensus labelling (`consensus_labels.jsonl`), and running full `gateway -> orchestrator -> ideation -> validators -> critic -> agentops -> verdict` integration tests across Member A + Member B services.

---

## 18. Future Improvements
- Execute `jobs/finetune/finetune_colab.ipynb` on Colab T4, publish quantized `Q4_K_M.gguf` as a GitHub Release asset, and load it into `scorer` Ollama sidecar in cluster.
- Add dense neural embedding model (e.g., `bge-small-en-v1.5`) in `services/kb/` once cluster memory limits are scaled above 512Mi.
- Enable TLS Ingress (`cert-manager`) and Prometheus + Grafana dashboards scraping `/metrics` across all services.
