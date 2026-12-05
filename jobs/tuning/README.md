# Verdict Threshold Tuning (`jobs/tuning`)

This directory contains offline, deterministic grid-search tuning and config-application scripts for the M11 Verdict Engine (`services/verdict/src/verdict_engine.py`).

## How to Run

### 1. Grid Search & Report Generation

Run `tune_verdict.py` against a labelled dataset (e.g. `fixtures/labeled_set_A.json` or the 5-idea starter `fixtures/labeled_set_demo.json`):

```bash
python jobs/tuning/tune_verdict.py \
  --labelled-set fixtures/labeled_set_demo.json \
  --out-dir eval/tuning
```

Generated artifacts in `--out-dir` (`eval/tuning` by default):
- `best_config.json` — full grid-search report, baseline vs best metrics, and `recommendation`
- `before_confusion_matrix.md` — 4x4 confusion matrix for the baseline config
- `after_confusion_matrix.md` — 4x4 confusion matrix for the best tuned config
- `before_after_comparison.md` — side-by-side metric deltas and both confusion matrices

### 2. Apply Recommended Thresholds

Once you have reviewed `eval/tuning/before_after_comparison.md`, apply the recommended thresholds to `config/verdict_config.yaml`:

```bash
python jobs/tuning/apply_tuning.py \
  --best-config eval/tuning/best_config.json \
  --config config/verdict_config.yaml
```

`apply_tuning.py` updates only `thresholds.T_go`, `thresholds.T_no`, and `thresholds.floor`, bumps `profile_weights_version` (e.g. `w2` -> `w3`), never modifies `weights`, and prints a unified diff.

## Search Grid

By default, `tune()` searches every valid combination (`T_no < T_go`) of:
- `presets`: `["startup", "portfolio", "course_project"]`
- `T_go_grid`: `[60, 65, 70, 75, 80]`
- `T_no_grid`: `[40, 45, 50, 55, 60]`
- `floor_grid`: `[1.0, 1.5, 2.0]`

For each idea, `DimensionScore` objects are built deterministically from `human_dimension_scores`, and `GateInputs` are derived from the student profile and `category` (matching `jobs/evaluation/run_eval.py`).

## Interpreting Before / After Confusion Matrices

Each confusion matrix is a 4x4 table with **Human** verdicts as rows and **System** verdicts as columns across:
`GO`, `PIVOT`, `NO-GO`, `INSUFFICIENT_EVIDENCE`.

- Diagonal cells (`Human == System`) count exact agreement.
- `agreement = matches / total`.

## Asymmetric Error Trade-Off (`false_positive_go` vs `false_negative_go`)

Per spec §10, **calling `GO` on a human `NO-GO` (`false_positive_go`) is worse than missing a `GO` (`false_negative_go`)**:
- `false_positive_go`: `system == "GO"` when `human == "NO-GO"` (sends a student down a bad path for weeks).
- `false_negative_go`: `system == "NO-GO"` when `human == "GO"` (missed opportunity, but avoids wasted effort).

Accordingly, `tune_verdict.py` ranks grid candidates by:
1. Highest `agreement` (descending)
2. Lowest `false_positive_go` (ascending)
3. Lowest `false_negative_go` (ascending), followed by deterministic parameter tie-breaking.
