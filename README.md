# Idea Generator with Go / No-Go (CS4032)

Multi-agent project discovery and validation system that collects grounded evidence from developer communities, scores ideas across six rubrics using a fine-tuned 1.5B scoring model, computes deterministic Go / Pivot / No-Go verdicts, and runs end-to-end inside Docker Compose and Kubernetes with default-deny NetworkPolicy isolation.

## Quick Start (Local Development & Verification)

### 1. Environment Setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
```

### 2. Run Full Stack with Docker Compose
```powershell
docker compose up --build -d
# Seed Postgres + Qdrant KB with the 1,532-card multi-source offline snapshot:
docker compose --profile seed up ingestion-seed
```
Services exposed locally:
- UI (`M1`): http://localhost:8080
- API Gateway (`M1`/`M2`): http://localhost:8000
- Verdict Engine (`M11`): http://localhost:8011
- Tool Layer (`M5`): http://localhost:8005
- Scouts (`M4`): http://localhost:8004
- Knowledge Base (`M6`): http://localhost:8006
- Niche & Trend Analyst (`M7`): http://localhost:8007
- Scoring Model (`M10`): http://localhost:8010
- Postgres (`5432`), Redis (`6379`), Qdrant (`6333`)

### 3. Tests, Lint, Types & Retrieval Gate
```powershell
# Lint & Typecheck
ruff check services/tools services/scouts services/kb services/analyst services/scorer jobs/ingestion jobs/finetune eval/retrieval tests
mypy --explicit-package-bases services/tools services/scouts services/kb services/analyst services/scorer jobs/ingestion jobs/finetune eval/retrieval tests

# Run Member 2 unit, platform manifest, retrieval CI gate, and E2E tests
pytest -v services/tools services/scouts services/kb services/analyst services/scorer jobs/ingestion jobs/finetune eval/retrieval tests
```

### 4. Data Ingestion & Retrieval Evaluation (M6i / M6)
```powershell
# Run M6 retrieval benchmark (25 queries across 1,532 cards: Vector vs Keyword vs Hybrid)
python -m eval.retrieval.run_eval

# Collect fresh live multi-source snapshot exclusively through M5 Tool Layer
python -m jobs.ingestion.collect_snapshot
```

### 5. Fine-Tuning Pipeline (M10t)
```powershell
# Build 432-example 6-dimension dataset (72 hand-checked, 80/20 split by idea_id)
python -m jobs.finetune.build_dataset

# GPU QLoRA training + GGUF Q4_K_M quantization: run jobs/finetune/finetune_colab.ipynb on Colab/Kaggle
# Compare Base 1.5B vs Fine-tuned 1.5B vs Hosted LLM on val.jsonl:
python -m jobs.finetune.evaluate_models
```

### 6. Kubernetes (`kind` + Calico NetworkPolicy) & CI/CD (M14)
```powershell
# Create local policy-enforcing cluster, build SHA-tagged images, deploy k8s/
.\scripts\kind-setup.ps1

# Deploy Member A services & HPA (optional when running full A+B cluster)
kubectl apply -f k8s/01b-configmaps-member-a.yaml -f k8s/04b-deployments-member-a.yaml -f k8s/04c-hpa-member-a.yaml

# Seed KB inside cluster & run checks
kubectl apply -f k8s/05-jobs-cronjobs.yaml
kubectl -n idea-validator top pods

# Prove NetworkPolicy blocks non-M5 internet egress while M5 succeeds
.\scripts\test_networkpolicy.ps1

# Demonstrate zero-downtime RollingUpdate & rollback
.\scripts\demo_rollout_rollback.ps1
```

### 7. Maintainer GHCR Publishing (`scouts:v0.1.1` & Service Images)
When authorized with GHCR package write permissions (`.github/workflows/publish.yml` runs automatically on `main` pushes / `v*` tags):
```powershell
# Push locally built corrected Scouts image (example for maintainer):
docker login ghcr.io -u <github-user>
docker push ghcr.io/ermish-codes/idea-validator-scouts:v0.1.1
# Update deployment & CronJobs in cluster:
kubectl -n idea-validator set image deployment/scouts scouts=ghcr.io/ermish-codes/idea-validator-scouts:v0.1.1
```

## Architecture & Decision Records
- [Schemas Contract](schemas/README.md)
- [ADR-001: Hybrid Search & Reranking](docs/decisions/01-hybrid-search-reranking.md)
- [ADR-002: Fine-Tuned Scorer & Hosted Fallback](docs/decisions/02-finetuned-scorer-fallback.md)
- [ADR-003: Single-Exit M5 & NetworkPolicy](docs/decisions/03-networkpolicy-egress-isolation.md)
- [Member B Final Report](docs/reports/member-b-final-report.md) & [Evidence Index](docs/Evidence/README.md)
- [AI-Usage Log](docs/ai_usage_log.md) & [Contribution Table](docs/contribution_table.md)
