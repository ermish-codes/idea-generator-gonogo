# ADR-002: Fine-Tuned 1.5B Scorer Container (M10) with Retry + Hosted Fallback

- **Date:** 2026-12-01
- **Owner:** Member 2 (Uswa)
- **Status:** Accepted
- **Affected Modules:** M10 (`services/scorer/`), M10t (`jobs/finetune/`), Schemas (`schemas/dimension_score.py`)

## Context
M9 validation runs up to 6 dimension scorers in parallel (`demand_pain`, `competition`, `differentiation`, `feasibility`, `risk`, `learning`). Running every dimension call against a hosted frontier LLM increases latency, cost, and API-quota risk. Conversely, an untuned 1B–3B local model frequently emits malformed JSON, ignores numeric rubric anchors, or invents nonexistent `evidence_ids`.

## Options Considered
1. **Hosted LLM only:** High schema accuracy, but higher marginal cost per validation run and network dependency.
2. **Untuned Base 1.5B model only:** Free local inference, but unreliable JSON compliance and uncalibrated 0–5 scores.
3. **QLoRA Fine-Tuned 1.5B (`Qwen2.5-1.5B-Instruct`) + Strict Guard + Hosted Fallback:**
   - Train QLoRA adapter on >=300 rubric-anchored examples (`72` hand-checked across all 6 dimensions and score levels 0–5, 80/20 split strictly by `idea_id`, zero overlap with `eval/labelled_set/`).
   - Package merged GGUF (`Q4_K_M`) via GitHub Releases (never in Git) served by Ollama/llama.cpp in M10.
   - M10 enforces: abstain immediately on empty evidence; parse JSON into `DimensionScore`; reject any hallucinated `evidence_ids` not in input context; retry once on primary model with explicit error hint; fall back cleanly to hosted LLM with Prometheus `scorer_fallbacks_total` counter + structured logging.

## Decision
Adopt **Option 3**. Deterministic M11 still owns final verdicts; M10 acts purely as a schema-enforced evidence-grounded dimension scorer.

## Consequences
- **Trade-off:** Fine-tuning requires Colab/Kaggle GPU for training runs; fallback requires `HOSTED_LLM_API_KEY` secret only when local inference fails twice.
- **Known failure pattern tracked:** Multi-hop regulatory/privacy edge cases (`risk` dimension nuances) remain harder for 1.5B models than 70B+ hosted models; M10t's `evaluate_models.py` explicitly isolates and reports such cases.
