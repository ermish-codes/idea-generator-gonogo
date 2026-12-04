# Orchestrator Service (M3)

Supervisor state machine driving the **Validate** and **Discover** workflows, coordinating `mock-kb`/M6, M9 (`validators`), M11 (`verdict`), M12 (`critic`), and M13 (`agentops`), streaming live SSE events, and enforcing run budgets.

## Workflows

### Validate
```
INTAKE -> EVIDENCE -> SCORERS -> FEATURES -> VERDICT -> CHALLENGE -> STABILITY -> CARD
```

### Discover
```
IDEATOR -> [GAP_ANALYST -> SKEPTIC -> CRITIC] (up to 3 rounds) -> VALIDATE SURVIVORS (top 3)
```

## Environment Variables

- `KB_SERVICE_URL=http://localhost:8006`
- `SCORER_SERVICE_URL=http://localhost:8009`
- `VERDICT_SERVICE_URL=http://localhost:8011`
- `CRITIC_SERVICE_URL=http://localhost:8012`
- `AGENTOPS_SERVICE_URL=http://localhost:8013`
- `OLLAMA_BASE_URL=http://localhost:11434`
- `OLLAMA_MODEL=llama3.2:3b`

## Running Locally & Tests

```bash
pytest services/orchestrator -v --cov=services/orchestrator/src --cov-report=term-missing
uvicorn services.orchestrator.src.main:app --host 0.0.0.0 --port 8003 --reload
```

## Live Demo Curl Examples

```bash
# Start Validate
curl -s -X POST http://localhost:8003/validate \
  -H "Content-Type: application/json" \
  -d '{"idea_text":"Offline Python lab grader for CS TAs","profile":{"user_id":"u1","skills":["python"],"hours_per_week":15,"weeks_available":12,"team_size":2,"compute":"laptop","goal":"portfolio","interests":["edtech"]}}'

# Stream SSE events
curl -N http://localhost:8003/runs/<RUN_ID>/events

# Start Discover
curl -s -X POST http://localhost:8003/discover \
  -H "Content-Type: application/json" \
  -d '{"niche":"devtools","profile":{"user_id":"u1","skills":["python"],"hours_per_week":15,"weeks_available":12,"team_size":2,"compute":"laptop","goal":"portfolio","interests":["devtools"]}}'
```
