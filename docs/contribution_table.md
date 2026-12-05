# Team Contribution Table (Guide §11.1)

Both team members fill and sign this table after verifying alignment against `git log --stat`.

| Area / Deliverable | Member 1 (Ermish, `ermish-codes`) | Member 2 (Uswa, `uswa-shafiq-505`) |
|---|---|---|
| **Core Architecture & Schemas** | Agreed Day-1 contracts; authored `idea_card`, `evidence`, `dimension_score`, `verdict`, `trace`, `profile` schemas | Agreed Day-1 contracts; authored `schemas/niche.py`, `config/allowlist.yaml`, `.dockerignore`, PR template, `.env.example` |
| **Product, Orchestration & Decisions** | M1 UI + API Gateway, M2 DB/Redis/Profile, M3 Orchestrator, M8 Ideation, M9 Validators, M11 Verdict Engine, M12 Critic & Guardrails, M13 AgenticOps (`services/*` merged to `main`) | Integration contracts & runtime env alignment across Compose/K8s |
| **Data, Knowledge Base & Scouts** | `services/mock_kb` (dev fixture) | M5 Tool Layer (`services/tools`), M4 Scouts (`services/scouts`), M6 Hybrid KB (`services/kb`), M6i Ingestion + 1,532-card snapshot (`jobs/ingestion`), M7 Niche & Trend Analyst (`services/analyst`) |
| **Rubrics (3 + 3)** | `rubrics/feasibility.yaml`, `rubrics/risk.yaml`, `rubrics/learning.yaml` (v3, merged) | `rubrics/demand_pain.yaml`, `rubrics/competition.yaml`, `rubrics/differentiation.yaml` (anchors 0–5 + worked examples) |
| **Scoring Model & Fine-Tuning** | Consensus labelling & report review | M10 Scoring Model (`services/scorer`), M10t 432-example 6-dim QLoRA pipeline + `audit_dataset.py` + Colab notebook + comparator (`jobs/finetune`) |
| **Evaluation & Quality** | M13 Evaluation Harness (`jobs/evaluation/`), Verdict Tuning, labelled schema | 25-query M6 Retrieval Evaluation + rerank ablation + CI Gate (`eval/retrieval`), 12 Member B benchmark ideas (`eval/labelled_set/`), M2 E2E test (`tests/integration/test_member2_e2e.py`) |
| **Platform, CI/CD & Kubernetes** | Branch protection, `publish.yml`, `k8s/04b-*`, `04c-*`, initial `gateway`/`verdict`/`ui` Dockerfiles | `.github/workflows/pr-checks.yml`, `Jenkinsfile`, service Dockerfiles, full `docker-compose.yml`, base `k8s/` suite (Deployments, StatefulSets, Jobs/CronJobs, HPA, Ingress, NetworkPolicy), `scripts/` (Calico kind setup, rollout/rollback, NetworkPolicy proof, eval/smoke scripts) |
| **PR Reviews, ADRs & Docs** | Reviewed Member B PRs; authored ADRs `003`–`005`; merge conflict PR evidence | Reviewed Member A PRs; authored ADRs `01`–`03` (`docs/decisions/`); Evidence Index (`docs/Evidence/README.md`), Platform/KB/Fine-tuning README & `docs/reports/member-b-final-report.md` |

## Signatures

- **Member 1 (Ermish):** _______________________ Date: __________
- **Member 2 (Uswa):** _________________________ Date: __________
