# Labelled Evaluation Set (Guide §10)

This directory holds the shared 16-24 idea+profile benchmark defined jointly by Member 1 (Ermish) and Member 2 (Uswa).
**Strict rule:** None of the ideas in `eval/labelled_set/` may ever appear in M10t fine-tuning train or validation splits (`jobs/finetune/` enforces zero overlap in tests).

## Files

| File | Owner | Purpose |
|---|---|---|
| `member2_ideas.jsonl` | Member 2 (Uswa) | 12 ideas + student profiles (3 clear GO, 3 clear NO-GO, 3 borderline/PIVOT, 3 INSUFFICIENT_EVIDENCE) |
| `member2_labels.jsonl` | Member 2 (Uswa) | Member 2's independent verdict + per-dimension labels on `member2_ideas.jsonl` (awaiting `member1_ideas.jsonl` to label those too) |
| `member1_ideas.jsonl` | Member 1 (Ermish) | Pending from Ermish: 8-12 ideas + student profiles |
| `member1_labels.jsonl` | Member 1 (Ermish) | Pending from Ermish: independent labels on all 20-24 ideas |
| `consensus_labels.jsonl` | Joint (A + B) | Agreed ground truth after resolving disagreements |
