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
pytest --import-mode=importlib -v services/tools services/scouts services/kb services/analyst services/scorer jobs/ingestion jobs/finetune eval/retrieval tests
```

### 4. Data Ingestion & Retrieval Evaluation (M6i / M6)
```powershell
# Run M6 retrieval benchmark (25 queries across 1,532 cards: Vector vs Keyword vs Hybrid RRF vs Hybrid+Rerank)
# Measured baseline: Recall@5 = 0.96, Precision@5 = 0.192, MRR@5 = 0.8933 (+0.1066 over raw RRF)
python -m eval.retrieval.run_eval

# Collect fresh live multi-source snapshot exclusively through M5 Tool Layer
python -m jobs.ingestion.collect_snapshot
```

### 5. Fine-Tuning Pipeline & Human Review (M10t)
```powershell
# 1) Build 432-example 6-dimension dataset (all rows default to review_status="pending", 80/20 split by idea_id)
python -m jobs.finetune.build_dataset

# 2) Export 60 stratified synthetic scenario examples (10/dim, balanced 0-5 scores & train/val, 0 calibration leakage)
python -m jobs.finetune.review_workflow export

# 3) After manually reviewing jobs/finetune/reviews/review_worksheet.csv (setting review_status, reviewer, reviewed_at):
python -m jobs.finetune.review_workflow apply
python -m jobs.finetune.audit_dataset

# 4) GPU QLoRA training + GGUF Q4_K_M quantization: run jobs/finetune/finetune_colab.ipynb on Colab/Kaggle T4
# 5) Optional local Ollama serving profile: docker compose --profile llm up -d ollama
# 6) Compare Base 1.5B vs Fine-tuned 1.5B vs Hosted LLM on val.jsonl:
python -m jobs.finetune.evaluate_models --out jobs/finetune/artifacts/eval_comparison.json --out-md jobs/finetune/artifacts/eval_comparison.md
```

### 6. Kubernetes (`kind` + Calico NetworkPolicy) & CI/CD (M14)
```powershell
# Create local policy-enforcing cluster, build SHA-tagged images, deploy k8s/
.\scripts\kind-setup.ps1

# Seed KB inside cluster & run checks
kubectl apply -f k8s/05-jobs-cronjobs.yaml
kubectl -n idea-validator top pods

# Prove NetworkPolicy blocks non-M5 internet egress while M5 succeeds
.\scripts\test_networkpolicy.ps1

# Demonstrate zero-downtime RollingUpdate & rollback
.\scripts\demo_rollout_rollback.ps1
```

## Product, Orchestration & AgenticOps (Member 1 Sections — To Be Appended)
- _Pending merge/alignment from Member 1 (`ermish-codes`): running UI, Gateway, Orchestrator, M8 Ideation, M9 Validators, Verdict tuning (`jobs/evaluation/run_eval.py`), and AgenticOps traces/drift reports._

## Architecture, Reports & Decision Records
- [Schemas Contract](schemas/README.md)
- [Labelled Evaluation Set](eval/labelled_set/README.md)
- [Member B Final Engineering Report](docs/reports/member-b-final-report.md)
- [Member B Evidence & Screenshot Index](docs/Evidence/README.md)
- [ADR-001: Hybrid Search & Reranking](docs/decisions/01-hybrid-search-reranking.md)
- [ADR-002: Fine-Tuned Scorer & Hosted Fallback](docs/decisions/02-finetuned-scorer-fallback.md)
- [ADR-003: Single-Exit M5 & NetworkPolicy](docs/decisions/03-networkpolicy-egress-isolation.md)
- [AI-Usage Log](docs/ai_usage_log.md) & [Contribution Table](docs/contribution_table.md)
