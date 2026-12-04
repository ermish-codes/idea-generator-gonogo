# AI-Usage Log (Guide §11.1)

Records substantive AI coding/writing assistance used during development, what was kept vs verified, and who reviewed each deliverable.

| Date | Member | Tool / Model | Task / Module | What AI Assisted With | Human Verification Performed |
|---|---|---|---|---|---|
| 2026-11-30 – 2026-12-01 | Member 2 (Uswa) | Antigravity | Schemas, 3 Rubrics (M10), M5 Tool Layer | Scaffolded `schemas/niche.py`, 3 rubric YAMLs (`0-5` worked examples), M5 allowlist/robots/SSRF/sanitiser | Verified with `ruff`, `mypy`, `pytest services/tools -v` (8/8 tests including injection variants & SSRF) |
| 2026-12-01 | Member 2 (Uswa) | Antigravity | M4 Scouts, M6 KB, M6i Ingestion, M7 Analyst | Implemented HN/GitHub/Dev.to/Reddit scouts routed through M5, Alembic KB migrations, hybrid BM25+vector retriever, niche clustering, 1,532-card snapshot | Collected live 1,532 cards across 3 sources via M5 (`collect_snapshot.py`); verified `eval/retrieval/run_eval.py` (Recall@5=0.96, MRR@5=0.8933) and `pytest` |
| 2026-12-01 | Member 2 (Uswa) | Antigravity | M10 Scorer, M10t Fine-tuning, M14 Platform | Built `/score` retry+fallback service, 432-row 6-dim QLoRA dataset builder, Colab training notebook, GitHub Actions CI, Jenkinsfile, Docker Compose, full `k8s/` + Calico scripts | Executed `build_dataset`, `test_finetune.py`, `test_platform_manifests.py`, `test_member2_e2e.py`, full `ruff` & `mypy` checks |
| _TBD_ | Member 1 (Ermish) | _TBD_ | M1, M2, M3, M8, M9, M11, M12, M13, 3 Rubrics | _To be completed by Ermish_ | _To be completed by Ermish_ |
