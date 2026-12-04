# Mock Knowledge Base Service (DEV-ONLY)

**DEV MOCK ONLY. Not M6. Swap `KB_SERVICE_URL` when real M6 is ready.**

This is a lightweight, keyword-overlap test fixture backed by `fixtures/mock_cards.json` (30 hand-curated cards) so M3 orchestration can be developed and tested locally without waiting for the real M6 service.

## Running Locally & Tests

```bash
pytest services/mock_kb -q
uvicorn services.mock_kb.src.main:app --host 0.0.0.0 --port 8006 --reload
```

## Example Curl (`POST /search`)

```bash
curl -s -X POST http://localhost:8006/search \
  -H "Content-Type: application/json" \
  -d '{"query": "slow export", "top_k": 5}'
```
