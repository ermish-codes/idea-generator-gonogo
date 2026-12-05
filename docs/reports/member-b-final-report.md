# Member B Final Engineering Report — Data, Model & Platform

**Project:** Idea Generator with Go / No-Go (CS4032)  
**Member B:** Uswa (`uswa-shafiq-505`) — Modules **M4, M5, M6, M6i, M7, M10, M10t, M14**, 3 Rubrics, Data Schemas, Shared Docs & Report  
**Teammate (Member A):** Ermish (`ermish-codes`) — Modules **M1, M2, M3, M8, M9, M11, M12, M13**, 3 Rubrics  
**Date:** 2026-12-05

---

## 1. Executive Summary
Member B designed, implemented, tested, and containerized the **data collection (M4), controlled internet tool layer (M5), hybrid RAG knowledge base (M6), repeatable ingestion (M6i), niche/trend analyst (M7), scoring model container (M10), fine-tuning & human-review pipeline (M10t), and CI/CD + Kubernetes delivery platform (M14)**. Verified deliverables include **1,532 unique real evidence cards** across 3 developer sources, hybrid retrieval achieving **Recall@5 = 0.96, Precision@5 = 0.192, and MRR@5 = 0.8933** (+0.1066 MRR gain from cross-signal reranking over raw RRF), strict Calico Kubernetes **NetworkPolicy** egress isolation limiting public internet access exclusively to M5, and an audited **432-example** six-dimension fine-tuning dataset with a **60-example stratified human-review worksheet**.

Remaining manual/external items are explicitly marked below so zero results are fabricated: genuine human approval of the 60 review rows (`0 / 60` applied pending manual inspection), live QLoRA GPU fine-tuning + 3-way evaluation on Colab/Kaggle, live Jenkins runs, a failing GitHub Actions screenshot, GHCR publishing via maintainer credentials, and consensus reconciliation with Member A's half of the labelled benchmark.

---

## 2. Architecture Overview
```text
Internet (Allow-listed domains only)
  │  (Kubernetes NetworkPolicy: ONLY app=tools allowed egress TCP 80/443)
  ▼
M5 Tools (:8005) ◄── M4 Scouts (:8004) & CronJobs
                          │
                          ▼
                     M6i Ingestion Job ──► M6 KB (:8006) ──► Postgres (:5432) + Qdrant (:6333)
                                                ▲
                                                ├── M7 Analyst (:8007) [niches, niche_stats, gaps]
                                                └── Downstream M8 Ideation / M9 Validators / M10 Scorer (:8010)
```

---

## 3. M4 Scouts & M5 Tool Layer
- **M5 (`services/tools/`):** Enforces `config/allowlist.yaml` domain allow-list, SSRF protection (blocking loopback, link-local `169.254.169.254`, RFC1918 private ranges), per-domain sliding-window RPM rate limits, `robots.txt` caching, Redis response caching (bypassable, non-200 never cached), and HTML/prompt-injection sanitisation.
- **M4 (`services/scouts/`):** Supports 5 sources (`hackernews`, `github`, `reddit`, `devto`, `stackexchange`), scheduled CronJobs (`k8s/05-jobs-cronjobs.yaml`), on-demand `POST /scout`, per-source `SourceRateLimiter` + exponential-backoff retries, exclusive routing through `M5FetchClient` (`TOOLS_SERVICE_URL` -> `TOOLS_URL`), and telemetry recording `sources`, `collected_at`, `duration_ms`, `fetched`, and `errors`.
- **NetworkPolicy Proof (`k8s/07-networkpolicy.yaml`):** Verified under Calico CNI in `kind`: `deploy/scouts` fails external HTTPS egress (`02-networkpolicy-blocked.png`) while `deploy/tools` succeeds (`03-networkpolicy-tools-allowed.png`).

---

## 4. Knowledge Base (M6) & Ingestion (M6i)
- **Storage:** PostgreSQL (`cards`, `card_sources`, `card_chunks`, `niches`, `niche_stats`, `ingestion_runs`) managed via Alembic (`services/kb/migrations/`), paired with Qdrant (`QDRANT_COLLECTION` env-configurable, Cosine 256-dim vectors).
- **Offline Snapshot (`data/snapshot/cards_snapshot.jsonl`):** **1,532 unique real cards** from 3 sources (`devto`, `github`, `hackernews`) producing `1,810` `card_xxxx#cN` chunks with repeatable idempotent ingestion (`added=0, dropped=1532` on repeat runs).
- **Hybrid Search & Retrieval Gate (`eval/retrieval/`):** Weighted RRF + cross-signal reranking over 25 hand-written queries (`Recall@5 >= 0.96`, `Precision@5 >= 0.192`, `MRR@5 >= 0.8933`):

| Mode | Corpus Cards | Recall@5 | Precision@5 | MRR@5 |
|---|---:|---:|---:|---:|
| Vector only | 1,532 | 0.6400 | 0.1280 | 0.5067 |
| Keyword only (BM25) | 1,532 | 0.9600 | 0.2320 | 0.8933 |
| Hybrid (RRF, no rerank) | 1,532 | 0.9600 | 0.1920 | 0.7867 |
| **Hybrid (RRF + Reranked)** | **1,532** | **0.9600** | **0.1920** | **0.8933** |

---

## 5. Niche & Trend Analyst (M7)
- `services/analyst/` clusters cards into named niches, computes monthly `niche_stats` time series persisted in PostgreSQL, labels `rising`, `flat`, and `saturated` trends, and serves gap summaries via `/gaps` for downstream M8/M9 consumers.

---

## 6. M10 Scorer & M10t Fine-Tuning Pipeline
- **M10 (`services/scorer/`):** Exposes `/score`, `/health`, `/ready`, `/metrics`. Abstains when `evidence` is empty, validates JSON against `DimensionScore`, requires every cited `evidence_id` to exist in `allowed_evidence_ids` (mixed valid+invalid lists rejected), retries once on invalid output, falls back to hosted OpenAI-compatible API with `scorer_fallbacks_total` metrics, and abstains cleanly if both fail.
- **M10t Dataset & Audit (`jobs/finetune/`):**
  - `432` examples (`361` train / `71` val across `132` unique `idea_id`s, `19.7%` val share, `0` train/val or `eval/labelled_set/` overlap).
  - Covers all **6 official rubrics** (`competition@v1`, `demand_pain@v3`, `differentiation@v1`, `feasibility@v3`, `learning@v3`, `risk@v3`) and all **36** dimension-score cells (`0–5`).
  - **Human Review Honesty Status (`0 / 60` applied — OUTSTANDING):** All `432` rows remain `review_status: "pending"` (`human_reviewed: false`, `reviewer: null`). `review_workflow.py export` generated a **60-row stratified scenario worksheet** (`10` per dimension, `34` train / `26` val, balanced score levels `0–5`, `0` synthetic calibration leakage) in `jobs/finetune/reviews/review_worksheet.csv` for manual inspection before training.
- **GPU Training & 3-Way Comparison Status (Pending External GPU Execution):**
  - `train_lora.py` & `finetune_colab.ipynb` target 4-bit NF4 QLoRA on `Qwen/Qwen2.5-1.5B-Instruct` -> FP16 merge -> `Q4_K_M` GGUF (`Modelfile.template`), to be uploaded as a GitHub Release asset (excluded from Git).
  - Local CPU-only Windows lacks CUDA GPU/Ollama/API keys, so live Base vs Fine-tuned vs Hosted metrics (**MAE, within-1 share, valid-JSON rate, real evidence IDs rate, latency, estimated cost**) + 1 failure case must be populated by running `finetune_colab.ipynb` on Colab/Kaggle GPU after human review completion.

---

## 7. Platform, CI/CD & Kubernetes (M14)
- **GitHub Actions (`.github/workflows/pr-checks.yml` & `publish.yml`):** Ruff lint, Mypy typecheck, Pytest (`--import-mode=importlib`) + retrieval CI gate, UI Vitest tests, `kubeconform` validation, SHA-tagged Docker builds, Trivy `CRITICAL` scans, and GHCR publish on `main`/`v*`. Protected `main` PR checks verified (`09-github-actions-all-checks-green.png`, `10-Merge-Block-Without-review-M2.png`).
- **Jenkins (`Jenkinsfile`, `scripts/smoke_test.sh`, `scripts/check_eval.sh`):** Lint, unit/retrieval tests, SHA image build, Trivy scan, registry push, Kubernetes rollout, `/health`+`/ready` smoke test, nightly `eval-job` (`H 2 * * *`), and automatic 8-service rollback on failure.
- **Containers & Kubernetes (`k8s/`, `docker-compose.yml`, `scripts/`):** Multi-stage non-root (`USER appuser`) Dockerfiles, Compose stack (including `--profile seed` and optional `--profile llm` Ollama service), Calico `kind` cluster setup (`scripts/kind-setup.ps1`), `RollingUpdate` (`maxUnavailable: 0`), probes, HPA, Ingress, StatefulSets/PVCs, CronJobs, and NetworkPolicies.

---

## 8. Remaining Blockers & Joint Dependencies (Member 1 / External)
1. **Manual Member 2 Actions:** Complete 60 human reviews in `jobs/finetune/reviews/review_worksheet.csv` (`review_workflow apply`), execute `jobs/finetune/finetune_colab.ipynb` on Colab T4, upload `.gguf` to GitHub Releases, run `evaluate_models.py` live + screenshot, trigger failing GitHub Actions & green/failing Jenkins runs.
2. **Member 1 (`ermish-codes`) Actions Needed:**
   - Supply `eval/labelled_set/member1_ideas.jsonl` and `member1_labels.jsonl` (or confirm using `fixtures/labeled_set_A.json` merged in PR #32) for consensus labelling (`consensus_labels.jsonl`).
   - Confirm M8 ideation wiring inside M3/`services/ideation/`, align M9 `validators` -> M10 `scorer` (`app-config-member-a` `SCORER_URL` collision), and deduplicate `k8s/04b-deployments-member-a.yaml` / `04c-hpa-member-a.yaml`.
   - PRs #34–#36 merged and `.github/workflows/publish.yml` (`47543111524`) published all 9 updated GHCR images (`:sha-2e7dd87f59862f8e7ce1bf22a1ae0c89d0f46d41`); remaining Member 1 sync is supplying Member 1's `README.md` run sections and Final Report Section 5 text for PDF compilation.
