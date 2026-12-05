# Evidence Index — Member B (Data, Model & Platform)

Tracks every screenshot/log evidence artifact in `docs/Evidence/`, separating verified existing screenshots from live runs and remaining user capture items.

## 1. Captured Screenshots Currently in `docs/Evidence/`

| Evidence Item | File(s) | Status |
|---|---|---|
| Healthy `kind` + Calico cluster pods | `docs/Evidence/01-kind-cluster-healthy.png` | Captured |
| NetworkPolicy: Scouts blocked from internet | `docs/Evidence/02-networkpolicy-blocked.png` | Captured |
| NetworkPolicy: Tools (`M5`) allowed | `docs/Evidence/03-networkpolicy-tools-allowed.png` | Captured |
| RollingUpdate failure with bad image (`ui` kept serving) | `docs/Evidence/04-rollout-bad-image-fails.png` | Captured |
| RollingUpdate `rollout undo` clean recovery | `docs/Evidence/05-rollout-undo-recovered.png` | Captured |
| Retrieval evaluation JSON metrics (25 queries) | `docs/Evidence/06-retrieval-eval.png` | Captured |
| Pytest suite pass results | `docs/Evidence/07-pytest-results.png`, `08-local-tests-passed_1..3.png` | Captured |
| GitHub Actions PR checks green | `docs/Evidence/09-github-actions-all-checks-green.png` | Captured |
| Protected `main` & PR review enforcement | `docs/Evidence/Branch_protection.png`, `10-Merge-Block-Without-review-M2.png`, `Merge_Block_Without_review_M1.png` | Captured |
| Merge conflict PR + resolution | `docs/Evidence/Conflict.png`, `merge_conflict.png`, `conflict_resolved.png` | Captured |
| Alembic DB migrations (`upgrade`/`downgrade`) | `docs/Evidence/Albemic updowngrade base.png`, `alembic-migration.png` | Captured |
| Smoke test (`/health` + `/ready`) | `docs/Evidence/11-smoke-test-health-readiness.png` | Captured |
| Old Scouts CronJob image-pull failure (`v0.1.0`) | `docs/Evidence/12-scouts-cronjob-image-pull-blocked.png` | Captured *(superseded locally once `v0.1.1` was loaded)* |

---

## 2. Verified Live Outputs Ready for Supplementary Screenshots (Run & Save to `docs/Evidence/`)

All items below were executed and verified in terminal / live `kind` cluster; capture screenshots where required for submission:

| Checklist # | Item | Verified Live Result | Recommended Filename |
|---|---|---|---|
| **1–5** | Scouts (`v0.1.1`) CronJob + 3+ sources + M5 `/fetch` & sanitisation | `scout-devto-verify` returned `{"fetched": 50, "errors": []}`; M5 `/fetch` returned `200`; tests verify HN/GitHub/Reddit/Dev.to/StackExchange + sanitiser | `13-scouts-cronjob-and-m5-fetch.png` |
| **7–8, 14–19** | Postgres (`cards=1532`, `card_chunks=1810`, `ingestion_runs=8`, 3 sources), Qdrant (`1810` points, `green`), repeat ingestion dedupe (`added=0, dropped=1532`) | Verified against `postgres-0`, `qdrant-0`, and `job/kb-seed-job` | `14-postgres-qdrant-ingestion-counts.png` |
| **9–13** | Hybrid retrieval + reranking (`MRR@5: 0.7867 -> 0.8933`), source/niche/date filters, 25-query CI gate | `eval/retrieval/run_eval.py` + `eval-job` inside `kind` (`1532` cards, `Recall@5=0.96, Precision@5=0.192, MRR@5=0.8933`) | `15-retrieval-rerank-and-eval-job.png` |
| **20–23** | Analyst clustering, `niche_stats`, `rising`/`saturated`/`flat` classifications, `/gaps` | `POST /analyze`: 10 niches (`ai-agents` rising, `devtools` saturated, etc.) + 12+ monthly `niche_stats` rows + cited gaps | `16-analyst-niches-stats-gaps.png` |
| **24–27, 31–32** | M10t dataset audit (`432` rows, `6` official rubrics, `36` cells, `72` hand-checked across `70` cards, `0` leakage) & M10 `/score` retry+fallback tests | `jobs.finetune.audit_dataset` + `services/scorer` 5 tests passed | `17-dataset-audit-and-scorer-tests.png` |
| **35–39, 42** | All 11 `kind` pods healthy, `kubectl top pods`, HPA, rollout/rollback, smoke test | All 11 pods `1/1 Running`; CPU `1m–11m`, RAM `10Mi–103Mi`; `gateway-hpa` active | `18-kind-kubectl-top-and-hpa.png` |
| **41, 47** | Trivy scan results (GitHub Actions PR Checks log) + E2E test (`M4->M5->M6i->M6->M7->M10`) | Trivy runs in `.github/workflows/pr-checks.yml`; `tests/integration/test_member2_e2e.py` passes | `19-trivy-scan-and-e2e-integration.png` |

---

## 3. External / Hardware-Blocked Items Requiring User / Maintainer Execution

| Checklist # | Item | Reason / Blocker | How to Capture |
|---|---|---|---|
| **28–30, 33–34** | QLoRA Training logs, settings, merged GGUF artifact, Base vs Fine-tuned vs Hosted comparison + 1 failure case | Local Windows machine has no GPU (`nvidia-smi` unavailable) & no Ollama/API key | Run `jobs/finetune/finetune_colab.ipynb` on Google Colab/Kaggle T4 GPU; screenshot training & `evaluate_models.py` table |
| **37 (live load)** | HPA active replica scaling (`1 -> 2+`) | Idle cluster CPU is `2%/70%` | Run brief load generator against `gateway` in `kind` and screenshot `kubectl -n idea-validator get hpa -w` |
| **40** | Jenkins pipeline execution screenshot | Jenkins server runs in maintainer/student CI environment | Point Jenkins at repo `Jenkinsfile`, trigger run + nightly eval, screenshot Stage View |
| **Maintainer GHCR** | Publish `idea-validator-scouts:v0.1.1` & updated `idea-validator-kb` to GHCR | Local machine lacks `ghcr.io` push credentials | Maintainer (`ermish-codes`) pushes `main` (`publish.yml`) or runs `docker push` |
