# M10t Synthetic Scenario Quality Screening Report

Generated automatically by `jobs/finetune/review_workflow.py`. **No examples are auto-approved.**
A real human reviewer must inspect and update `review_status` (`approved`, `rejected`, or `needs_correction`),
`reviewer`, and ISO-8601 `reviewed_at` inside `jobs/finetune/reviews/review_worksheet.csv`.

- **Selected for review:** 60 synthetic scenario examples (0 calibration examples; stratified across all 6 dimensions and score levels 0-5)
- **Total flagged items:** 23

## Quality Flag Counts

| Flag | Count | Why Human Attention Is Needed |
|---|---:|---|
| `GENERIC_SYNTHETIC_SCENARIO` | 0 | Idea description uses templated anchor wording instead of a concrete real product pitch |
| `ZERO_SCORE_WITH_POSITIVE_EVIDENCE` | 5 | Score is 0.0 despite citing real KB evidence cards containing active products/threads |
| `LOW_EVIDENCE_OVERLAP` | 21 | Cited KB card text has < 2 domain keywords overlapping the idea + rationale |
| `RATIONALE_SCORE_MISMATCH` | 3 | Rationale wording polarity may conflict with assigned numeric score |

## Sample Suspicious Examples Requiring Review

| Example ID | Dim | Score | Flags | Idea Snippet | Cited Evidence Snippet |
|---|---|---:|---|---|---|
| `ex_11733d91e9` | competition | 0.0 | `ZERO_SCORE_WITH_POSITIVE_EVIDENCE; LOW_EVIDENCE_OVERLAP` | Basic URL Shortener Clone With SQLite: Standard redirec... | [card_741f884a8d#c0] frain-dev/convoy: The Cloud Native Webhooks ... |
| `ex_1aa9a0e437` | competition | 0.0 | `ZERO_SCORE_WITH_POSITIVE_EVIDENCE; LOW_EVIDENCE_OVERLAP` | Yet Another Generic Todo List App With Dark Mode: Basic... | [card_a439da87fb#c0] Choosing a Workflow Agent for Software Risk ... |
| `ex_956c6d855d` | competition | 1.0 | `LOW_EVIDENCE_OVERLAP` | Unauthorized LinkedIn Profile Mass-Harvesting Cold-DM B... | [card_44fe9386b1#c0] adnanh/webhook: webhook is a lightweight inc... |
| `ex_0c3e0d4e96` | demand_pain | 1.0 | `LOW_EVIDENCE_OVERLAP` | Yet Another Generic Todo List App With Dark Mode: Basic... | [card_a439da87fb#c0] Choosing a Workflow Agent for Software Risk ... |
| `ex_551a1df7e6` | demand_pain | 1.0 | `LOW_EVIDENCE_OVERLAP` | Yet Another Generic Todo List App With Dark Mode: Basic... | [card_a439da87fb#c0] Choosing a Workflow Agent for Software Risk ... |
| `ex_64875af5b3` | demand_pain | 3.0 | `LOW_EVIDENCE_OVERLAP` | Unauthorized LinkedIn Profile Mass-Harvesting Cold-DM B... | [card_44fe9386b1#c0] adnanh/webhook: webhook is a lightweight inc... |
| `ex_23228a48b7` | demand_pain | 1.0 | `LOW_EVIDENCE_OVERLAP` | Basic URL Shortener Clone With SQLite: Standard redirec... | [card_741f884a8d#c0] frain-dev/convoy: The Cloud Native Webhooks ... |
| `ex_3974efce17` | differentiation | 0.0 | `ZERO_SCORE_WITH_POSITIVE_EVIDENCE; LOW_EVIDENCE_OVERLAP` | Yet Another Generic Todo List App With Dark Mode: Basic... | [card_a439da87fb#c0] Choosing a Workflow Agent for Software Risk ... |
| `ex_74caf22e5a` | differentiation | 0.0 | `ZERO_SCORE_WITH_POSITIVE_EVIDENCE; LOW_EVIDENCE_OVERLAP` | Yet Another Generic Todo List App With Dark Mode: Basic... | [card_a439da87fb#c0] Choosing a Workflow Agent for Software Risk ... |
| `ex_2851bb576a` | differentiation | 1.0 | `LOW_EVIDENCE_OVERLAP` | Unauthorized LinkedIn Profile Mass-Harvesting Cold-DM B... | [card_44fe9386b1#c0] adnanh/webhook: webhook is a lightweight inc... |
| `ex_3ab64205c6` | differentiation | 0.0 | `ZERO_SCORE_WITH_POSITIVE_EVIDENCE; LOW_EVIDENCE_OVERLAP` | Basic URL Shortener Clone With SQLite: Standard redirec... | [card_741f884a8d#c0] frain-dev/convoy: The Cloud Native Webhooks ... |
| `ex_1ce31d2202` | feasibility | 5.0 | `RATIONALE_SCORE_MISMATCH` | Markdown Repo Doc-Drift Detector & Auto-Updater: CI che... | [card_2fea91f462#c0] eli64s/readme-ai: README file generator, pow... |
| `ex_8e5b844fb7` | feasibility | 1.0 | `LOW_EVIDENCE_OVERLAP` | Unauthorized LinkedIn Profile Mass-Harvesting Cold-DM B... | [card_44fe9386b1#c0] adnanh/webhook: webhook is a lightweight inc... |
| `ex_0c47607f59` | feasibility | 2.0 | `LOW_EVIDENCE_OVERLAP` | Unauthorized LinkedIn Profile Mass-Harvesting Cold-DM B... | [card_44fe9386b1#c0] adnanh/webhook: webhook is a lightweight inc... |
| `ex_1b9d8e0583` | learning | 0.0 | `LOW_EVIDENCE_OVERLAP` | Basic URL Shortener Clone With SQLite: Standard redirec... | [card_741f884a8d#c0] frain-dev/convoy: The Cloud Native Webhooks ... |
| `ex_0a76ac6131` | learning | 1.0 | `LOW_EVIDENCE_OVERLAP` | Yet Another Generic Todo List App With Dark Mode: Basic... | [card_a439da87fb#c0] Choosing a Workflow Agent for Software Risk ... |
| `ex_3d8e5f9dce` | learning | 0.0 | `LOW_EVIDENCE_OVERLAP` | Unauthorized LinkedIn Profile Mass-Harvesting Cold-DM B... | [card_44fe9386b1#c0] adnanh/webhook: webhook is a lightweight inc... |
| `ex_9a29b914eb` | learning | 1.0 | `LOW_EVIDENCE_OVERLAP` | Unauthorized LinkedIn Profile Mass-Harvesting Cold-DM B... | [card_44fe9386b1#c0] adnanh/webhook: webhook is a lightweight inc... |
