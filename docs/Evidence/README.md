# Evidence Index — Member B (Data, Model & Platform)

Tracks every verified screenshot/log artifact in `docs/Evidence/` alongside remaining manual/external captures required for submission.

## 1. Captured Screenshots Currently in `docs/Evidence/`

| Evidence Item | File(s) | Status |
|---|---|---|
| Healthy `kind` + Calico cluster pods | `docs/Evidence/01-kind-cluster-healthy.png` | Captured |
| NetworkPolicy: Scouts blocked from internet | `docs/Evidence/02-networkpolicy-blocked.png` | Captured |
| NetworkPolicy: Tools (`M5`) allowed | `docs/Evidence/03-networkpolicy-tools-allowed.png` | Captured |
| RollingUpdate failure with bad image (`ui` kept serving) | `docs/Evidence/04-rollout-bad-image-fails.png` | Captured |
| RollingUpdate `rollout undo` clean recovery | `docs/Evidence/05-rollout-undo-recovered.png` | Captured |
| Retrieval evaluation JSON metrics (25 queries) | `docs/Evidence/06-retrieval-eval.png` | Captured |
| Pytest suite pass results | `docs/Evidence/07-pytest-results.png`, `08-local-tests-passed_1.png`, `08-local-tests-passed_2.png`, `08-local-tests-passed_3.png` | Captured |
| GitHub Actions PR checks green | `docs/Evidence/09-github-actions-all-checks-green.png` | Captured |
| Protected `main` & PR review enforcement | `docs/Evidence/Branch_protection.png`, `10-Merge-Block-Without-review-M2.png`, `Merge_Block_Without_review_M1.png` | Captured |
| Merge conflict PR + resolution | `docs/Evidence/Conflict.png`, `merge_conflict.png`, `conflict_resolved.png` | Captured |
| Alembic DB migrations (`upgrade`/`downgrade`) | `docs/Evidence/Albemic updowngrade base.png`, `alembic-migration.png` | Captured |
| Smoke test (`/health` + `/ready`) | `docs/Evidence/11-smoke-test-health-readiness.png` | Captured |
| Old Scouts CronJob image-pull error (`v0.1.0`) | `docs/Evidence/12-scouts-cronjob-image-pull-blocked.png` | Captured *(superseded locally once `v0.1.1` was tested)* |
| M10t dataset distribution, audit & scorer tests | `docs/Evidence/13-dataset-distribution.png`, `14-scorer-tests.png`, `15-Finetune-tests.png`, `16-combined-tests.png`, `17-distribution-audit.png` | Captured |

---

## 2. Still Required / External Captures for Final Submission (Do Not Fabricate)

| Section 6 Requirement | Blocker / Dependency | How to Capture |
|---|---|---|
| **Failing GitHub Actions run** | Requires triggering a deliberate test/lint failure in a PR branch | Open a test PR violating a check, screenshot failed GitHub Actions check, then revert cleanly |
| **Green and failing Jenkins run** | Requires live Jenkins controller + `Jenkinsfile` webhook/SCM polling | Run `Jenkinsfile` on Jenkins (once failing e.g. on failed gate/smoke, once green including nightly `eval-job`), screenshot Stage View |
| **The fine-tuning comparison** | Requires completing 60 human reviews in `jobs/finetune/reviews/review_worksheet.csv` + running `jobs/finetune/finetune_colab.ipynb` on Colab/Kaggle GPU + live hosted API key | Execute notebook cells on T4 GPU, run `evaluate_models.py`, screenshot 3-way table + 1 failure case |
| **Clean Scouts CronJob (`v0.1.1+`) & live HPA scaling *(optional upgrade)*** | Updated `scouts`/`kb` images published to GHCR by maintainer (`ermish-codes`) or loaded into `kind` | Run CronJob + `kubectl -n idea-validator top pods` / `get hpa -w` under load |
