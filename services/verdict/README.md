# Verdict Engine Service (M11)

Deterministic, stateless FastAPI service that evaluates 6-dimension idea scores, hard gates, confidence, challenge penalties, sensitivity analysis, and what-if simulations. No LLM calls, no database dependency, and no randomness — identical inputs always produce identical verdicts.

## Running Tests

From the `idea-generator` repository root:

```bash
pytest services/verdict -q
```

With coverage:

```bash
pytest --cov=services/verdict/src --cov-report=term-missing services/verdict -q
```

Lint and type-check:

```bash
ruff check services/verdict
mypy --strict services/verdict/src/verdict_engine.py
```

## Running Locally

From `idea-generator/`:

```bash
uvicorn services.verdict.src.main:app --host 0.0.0.0 --port 8011 --reload
```

Or with Docker (build context at `idea-generator/`):

```bash
docker build -f services/verdict/Dockerfile -t verdict-service .
docker run --rm -p 8011:8011 verdict-service
```

Endpoints:
- `POST /verdict` — compute a `Verdict` from profile, 6 dimension scores, gates, and optional config
- `POST /whatif` — apply a dimension score change, bump `version`, and recompute `Verdict`
- `GET /health` — liveness check (`{"status": "ok"}`)
- `GET /ready` — readiness check (`{"status": "ready"}`)
- `GET /metrics` — Prometheus text metrics (`verdict_requests_total`, `verdict_latency_seconds`)

## Example Request (`POST /verdict`)

```bash
curl -s -X POST http://localhost:8011/verdict \
  -H "Content-Type: application/json" \
  -d '{
    "idea_id": "idea_1",
    "version": 1,
    "run_id": "run_1",
    "profile": {
      "user_id": "stu_1",
      "skills": ["python", "fastapi"],
      "hours_per_week": 15,
      "weeks_available": 12,
      "team_size": 2,
      "compute": "laptop",
      "goal": "portfolio",
      "interests": ["devtools"]
    },
    "dimension_scores": [
      {"dimension": "demand_pain", "score": 3.5, "confidence": 0.8, "evidence_ids": ["e1"], "reason": "Strong user pain", "rubric_version": "r5", "model": "scorer-v1"},
      {"dimension": "competition", "score": 2.0, "confidence": 0.8, "evidence_ids": ["e2"], "reason": "Crowded niche", "rubric_version": "r5", "model": "scorer-v1"},
      {"dimension": "differentiation", "score": 3.0, "confidence": 0.8, "evidence_ids": ["e3"], "reason": "Clear angle", "rubric_version": "r5", "model": "scorer-v1"},
      {"dimension": "feasibility", "score": 4.0, "confidence": 0.8, "evidence_ids": ["e4"], "reason": "Achievable in 12w", "rubric_version": "r5", "model": "scorer-v1"},
      {"dimension": "risk", "score": 3.5, "confidence": 0.8, "evidence_ids": ["e5"], "reason": "Low compliance risk", "rubric_version": "r5", "model": "scorer-v1"},
      {"dimension": "learning", "score": 4.5, "confidence": 0.8, "evidence_ids": ["e6"], "reason": "High portfolio value", "rubric_version": "r5", "model": "scorer-v1"}
    ],
    "gates": {
      "n_independent_sources": 4,
      "n_platforms": 2,
      "estimated_effort_hours": 150,
      "available_hours": 360,
      "has_legal_or_safety_blocker": false,
      "blocker_name": null,
      "has_same_user_clone": false,
      "clone_product_name": null,
      "differentiation_score": 3.0
    }
  }'
```
