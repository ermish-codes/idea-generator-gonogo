# M10 Scoring Model Service (`services/scorer`)

Serves the fine-tuned 1B–3B scoring model (via Ollama / llama.cpp OpenAI-compatible endpoint) behind `POST /score`.

## Guarantees
- Abstains (`{"abstain": true, "reason": ...}`) when no evidence items are supplied.
- Validates every output against `DimensionScore` and ensures cited `evidence_ids` belong to the input evidence list.
- Retries once on invalid JSON/schema/hallucinated IDs, then falls back to the hosted model with structured + Prometheus fallback logging.
- Exposes `/health`, `/ready`, `/metrics`.
