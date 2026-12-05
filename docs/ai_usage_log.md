# AI-Usage Log (Guide §11.1)

Records substantive AI coding/writing assistance used during development, what was kept vs verified, and who reviewed each deliverable.

| Date | Member | Tool / Model | Task / Module | What AI Assisted With | Human Verification Performed |
|---|---|---|---|---|---|
| 2026-11-30 – 2026-12-01 | Member 2 (Uswa) | Antigravity | Schemas, 3 Rubrics (M10), M5 Tool Layer | Scaffolded `schemas/niche.py`, 3 rubric YAMLs (`0-5` worked examples), M5 allowlist/robots/SSRF/sanitiser | Verified with `ruff`, `mypy`, `pytest services/tools -v` (8/8 tests including injection variants & SSRF) |
| 2026-12-01 | Member 2 (Uswa) | Antigravity | M4 Scouts, M6 KB, M6i Ingestion, M7 Analyst | Implemented HN/GitHub/Dev.to/Reddit scouts routed through M5, Alembic KB migrations, hybrid BM25+vector retriever, niche clustering, 1,532-card snapshot | Collected live 1,532 cards across 3 sources via M5 (`collect_snapshot.py`); verified `eval/retrieval/run_eval.py` (Recall@5=0.96, MRR@5=0.8933) and `pytest` |
| 2026-12-01 | Member 2 (Uswa) | Antigravity | M10 Scorer, M10t Fine-tuning, M14 Platform | Built `/score` retry+fallback service, 432-row 6-dim QLoRA dataset builder, Colab training notebook, GitHub Actions CI, Jenkinsfile, Docker Compose, full `k8s/` + Calico scripts | Executed `build_dataset`, `test_finetune.py`, `test_platform_manifests.py`, `test_member2_e2e.py`, full `ruff` checks |
| 2026-12-05 | Member 2 (Uswa) | Antigravity | Final Member B Audit, Coverage Expansion, M14 Fixes & Report | Added missing unit tests across M4/M5/M6/M6i/M7/M10, added `Precision@5` & rerank ablation, rebuilt M10t dataset with all 6 merged rubrics + `audit_dataset.py`, fixed `kb` Dockerfile & Jenkins rollback coverage, authored Evidence Index + Final Report | Verified pytest per-phase suites (`17`, `11`, `8`, `5` passed), audited dataset (`432` rows, `36` cells, `0` leakage), verified live `kind` cluster (`1532` seeded cards, repeat dedupe `dropped=1532`, Qdrant `1810` points, `eval-job`, `scout-devto-verify`, `kubectl top pods`) |
| _TBD_ | Member 1 (Ermish) | _TBD_ | M1, M2, M3, M8, M9, M11, M12, M13, 3 Rubrics | _To be completed by Ermish_ | _To be completed by Ermish_ |
