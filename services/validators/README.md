# Validation Agents Service (M9)

FastAPI service running 4 parallel rubric-based LLM scorers across all 6 evaluation dimensions (`demand_pain`, `competition`, `differentiation`, `feasibility`, `risk`, `learning`).

## Prerequisites

For live scoring, ensure Ollama is running with `llama3.2:3b` pulled:

```bash
ollama serve
ollama pull llama3.2:3b
```

## Running Tests

Tests mock `LLMClient` and do not require Ollama or network access:

```bash
pytest services/validators -q
pytest services/validators --cov=services/validators/src --cov-report=term-missing
ruff check services/validators
mypy --strict services/validators/src
```

## Running Locally

From `idea-generator/`:

```bash
uvicorn services.validators.src.main:app --host 0.0.0.0 --port 8009 --reload
```

## Example Request

```bash
curl -s -X POST http://localhost:8009/score \
  -H "Content-Type: application/json" \
  -d @fixtures/demo_request.json
```
