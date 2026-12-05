# M10t Fine-Tuning Pipeline

Trains a small (1.5B) local scoring model for **M10** (`services/scorer/`) using QLoRA on Colab/Kaggle GPU.

## Current Status (Verified Honest State)

- **Generated dataset (`jobs/finetune/data/`):** `432` synthetic examples (`361` train / `71` val split strictly by `idea_id`, `0` leakage with `eval/labelled_set/`) covering all **6 official YAML rubrics** (`competition@v1`, `demand_pain@v3`, `differentiation@v1`, `feasibility@v3`, `learning@v3`, `risk@v3`) and all **6 score levels (`0–5`)**.
- **Human review status (`0 / 60` complete — OUTSTANDING):** Every generated example starts as `example_origin: "synthetic_calibration"` or `"synthetic_scenario"` with `human_reviewed: false`, `review_status: "pending"`, `reviewer: null`, `reviewed_at: null`. **Zero examples are human-reviewed yet.**
- **Quality screening (`jobs/finetune/reviews/suspicious_examples.md`):** Automated quality audit flagged all 72 synthetic calibration items (`GENERIC_SYNTHETIC_SCENARIO`, `LOW_EVIDENCE_OVERLAP`, `ZERO_SCORE_WITH_POSITIVE_EVIDENCE`, `RATIONALE_SCORE_MISMATCH`) for human scrutiny and revision/replacement before approval.
- **GPU training status (`pending`):** No local GPU (`nvidia-smi` unavailable), so QLoRA training has **not** run locally yet.
- **Model evaluation status (`pending`):** `evaluate_models.py` is implemented and unit-tested, separating HTTP failures from model validation errors and labelling hosted API costs as estimated (`~$`), but live 3-way comparison results (`Base` vs `Fine-tuned` vs `Hosted`) remain pending until trained on Colab/Kaggle GPU.
- **Scorer evidence check (`services/scorer/src/prompting.py`):** Every cited `evidence_id` must exist in `allowed_evidence_ids` (mixed valid+invalid lists and empty lists are rejected). Syntactic membership does not prove semantic relevance, which requires human/downstream review.

---

## Pipeline & Review Workflow

1. **Generate synthetic dataset & run 80/20 split by `idea_id`:**
   ```bash
   python -m jobs.finetune.build_dataset
   ```
2. **Export human-review worksheet & quality flags (>=60 examples required):**
   ```bash
   python -m jobs.finetune.review_workflow export --sample-size 72
   ```
   Reviewers inspect `jobs/finetune/reviews/review_worksheet.csv`, set `review_status` (`approved`, `rejected`, or `needs_correction`), fill `reviewer`, ISO-8601 `reviewed_at`, optional `corrected_score`, and `review_notes`, then apply:
   ```bash
   python -m jobs.finetune.review_workflow apply
   ```
   *(Rejected, pending, and `needs_correction` items are never counted as human-reviewed; missing `reviewer` or `reviewed_at` raises an error.)*

3. **Run strict compliance audit (`jobs/finetune/data/dataset_audit.json`):**
   ```bash
   python -m jobs.finetune.audit_dataset
   ```

4. **Train QLoRA adapter & merge weights (GPU — Colab/Kaggle T4):**
   Once human review compliance (`>=60` approved) is complete, open `jobs/finetune/finetune_colab.ipynb` or run:
   ```bash
   python -m jobs.finetune.train_lora --base-model Qwen/Qwen2.5-1.5B-Instruct --epochs 3 --lr 2e-4 --lora-r 16
   ```

5. **Release asset (NOT Git):**
   Upload `idea-scorer-1.5b-q4_k_m.gguf` + `Modelfile.template` to a GitHub Release (`model-v1`), never inside Git (`.gitignore` excludes `*.gguf`, `*.safetensors`, `outputs/`, `artifacts/`).

6. **Evaluate Base vs Fine-tuned vs Hosted (Live Endpoints Only):**
   ```bash
   python -m jobs.finetune.evaluate_models
   ```
