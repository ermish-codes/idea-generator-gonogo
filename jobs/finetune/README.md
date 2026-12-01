# M10t Fine-Tuning Pipeline

Trains a small (1.5B) local scoring model for **M10** (`services/scorer/`) using QLoRA on free Colab/Kaggle GPU.

## Pipeline Steps

1. **Build dataset (80/20 split by `idea_id`, >= 300 examples, >= 60 hand-checked):**
   ```bash
   python -m jobs.finetune.build_dataset
   ```
   Outputs:
   - `jobs/finetune/data/dataset_full.jsonl` (432 examples across all 6 dimensions and levels 0-5; 72 hand-checked)
   - `jobs/finetune/data/train.jsonl` (361 examples)
   - `jobs/finetune/data/val.jsonl` (71 examples, strictly zero `idea_id` overlap with `train.jsonl` or `eval/labelled_set/`)

2. **Train QLoRA adapter & merge weights (GPU — Colab/Kaggle T4):**
   Open `jobs/finetune/finetune_colab.ipynb` or run:
   ```bash
   python -m jobs.finetune.train_lora --base-model Qwen/Qwen2.5-1.5B-Instruct --epochs 3 --lr 2e-4 --lora-r 16
   ```

3. **Release asset (NOT Git):**
   Upload `idea-scorer-1.5b-q4_k_m.gguf` + `Modelfile.template` to a GitHub Release (`model-v1`), never inside the Git repository (`.gitignore` excludes `*.gguf`, `*.safetensors`, `outputs/`, `artifacts/`).

4. **Evaluate Base vs Fine-tuned vs Hosted:**
   ```bash
   python -m jobs.finetune.evaluate_models
   ```
   Reports MAE, within-1 share, valid-JSON rate, real `evidence_ids` rate, latency, cost per 100 calls, and failure cases where fine-tuning did not help.
