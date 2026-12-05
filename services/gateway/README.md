# Gateway Service (M2: Profile, Session, and Cache)

FastAPI gateway providing JWT authentication, versioned student profile persistence in PostgreSQL, versioned Redis caching, Prometheus metrics, and health/readiness probes.

## Running Migrations

From the `idea-generator` repository root:

```bash
alembic -c services/gateway/alembic.ini upgrade head
```

Rollback:

```bash
alembic -c services/gateway/alembic.ini downgrade base
```

## Starting the Gateway

```bash
uvicorn services.gateway.src.main:app --host 0.0.0.0 --port 8000 --reload
```

Or via Docker Compose:

```bash
docker compose up --build gateway
```

## Running Tests & Coverage

```bash
ruff check services/gateway
pytest services/gateway -q
pytest services/gateway --cov=services/gateway/src --cov-report=term-missing
```

## Curl Examples

Register:

```bash
curl -s -X POST http://localhost:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "student@nu.edu.pk", "password": "strongpassword123"}'
```

Login:

```bash
curl -s -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "student@nu.edu.pk", "password": "strongpassword123"}'
```

Upsert Profile (bumps `version` on each `PUT`):

```bash
curl -s -X PUT http://localhost:8000/profile \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "skills": ["python", "fastapi", "postgres"],
    "hours_per_week": 15,
    "weeks_available": 12,
    "team_size": 2,
    "compute": "laptop",
    "goal": "portfolio",
    "interests": ["devtools", "edtech"]
  }'
```

Get Profile:

```bash
curl -s http://localhost:8000/profile \
  -H "Authorization: Bearer <TOKEN>"
```

Validate Idea (returns `run_id` + `events_url`):

```bash
curl -s -X POST http://localhost:8000/validate \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"idea_text": "Offline VS Code grader for CS TAs"}'
```

Stream SSE Events:

```bash
curl -N http://localhost:8000/runs/<RUN_ID>/events \
  -H "Authorization: Bearer <TOKEN>"
```

Run What-If Simulation:

```bash
curl -s -X POST http://localhost:8000/ideas/<IDEA_ID>/whatif \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"original_verdict": {...}, "change": {"dimension": "competition", "new_score": 3.0}, "profile": {...}}'
```

Compare Two Ideas:

```bash
curl -s "http://localhost:8000/compare?a=<IDEA_A>&b=<IDEA_B>" \
  -H "Authorization: Bearer <TOKEN>"
```
