# Team Contribution Table (Guide §11.1)

Both team members fill and sign this table after verifying alignment against `git log --stat`.

| Area / Deliverable | Member 1 (Ermish, `ermish-codes`) | Member 2 (Uswa, `uswa-shafiq-505`) |
|---|---|---|
| **Core Architecture & Schemas** | Agreed Day-1 contracts; authored `idea_card`, `evidence`, `dimension_score`, `verdict`, `trace`, `profile` schemas | Agreed Day-1 contracts; authored `schemas/niche.py`, `config/allowlist.yaml`, `.dockerignore`, PR template, `.env.example` |
| **Product, Orchestration & Decisions** | M1 UI + API Gateway, M2 DB/Redis/Profile, M3 Orchestrator, M8 Ideation, M9 Validators, M11 Verdict Engine, M12 Guardrails, M13 AgenticOps *(in progress on M1 branches)* | Integration contracts & runtime env alignment across Compose/K8s |
| **Data, Knowledge Base & Scouts** | — | M5 Tool Layer (`services/tools`), M4 Scouts (`services/scouts`), M6 Hybrid KB (`services/kb`), M6i Ingestion + 1,532-card snapshot (`jobs/ingestion`), M7 Niche & Trend Analyst (`services/analyst`) |
| **Rubrics (3 + 3)** | `feasibility`, `risk`, `learning` *(pending merge)* | `rubrics/demand_pain.yaml`, `rubrics/competition.yaml`, `rubrics/differentiation.yaml` (anchors 0–5 + worked examples) |
| **Scoring Model & Fine-Tuning** | Consensus labelling & report review | M10 Scoring Model (`services/scorer`), M10t 432-example 6-dim QLoRA pipeline, human-review workflow & audit, Colab notebook, comparator (`jobs/finetune`) |
| **Evaluation & Quality** | M13 Evaluation Harness, Verdict Tuning, half of labelled set | 25-query M6 Retrieval Evaluation + CI Gate (`eval/retrieval`), half of labelled set (`eval/labelled_set/member2_ideas.jsonl`, `member2_labels.jsonl`), M2 E2E test (`tests/integration/test_member2_e2e.py`) |
| **Platform, CI/CD & Kubernetes** | Branch protection, initial `gateway`/`verdict`/`ui` Dockerfiles & Postgres/Redis compose | `.github/workflows/pr-checks.yml`, `Jenkinsfile`, all 9 service Dockerfiles, full `docker-compose.yml`, complete `k8s/` suite (Deployments, StatefulSets, Jobs/CronJobs, HPA, Ingress, NetworkPolicy), `scripts/` (Calico kind setup, rollout/rollback, NetworkPolicy proof) |
| **PR Reviews, ADRs & Docs** | Reviews B's PRs; writes 2 ADRs; leads Final Report summary/verdict/AgenticOps | Reviews A's PRs; authored 3 ADRs (`docs/decisions/`); Platform/KB/Fine-tuning README, Evidence Index & Member B Final Report (`docs/reports/member-b-final-report.md`) |
| **Modules owned** | M1, M2, M3, M8 (in M3), M9, M11, M12, M13 | M4, M5, M6, M6i, M7, M10, M10t, M14 |
| **Major PRs authored** | TBD | 13+ merged PRs (PRs #12, #24, #26, #27, #30, #33–#36) |
| **PRs reviewed** | TBD | 1+ PR review |
| **Commits** | TBD | 27+ commits on `main` |
| **Approximate hours** | TBD | TBD |
| **Design decision records** | ADR-003 (injection), ADR-004 (trace), ADR-005 (orchestrator) | ADR-001 (hybrid search), ADR-002 (fine-tuned scorer), ADR-003 (NetworkPolicy) |


## Signatures

- **Member 1 (Ermish):** _______________________ Date: __________
- **Member 2 (Uswa):** _________________________ Date: __________
