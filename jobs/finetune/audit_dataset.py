"""Audit M10t fine-tuning dataset, genuine human review status, rubrics, splits, and citations."""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from jobs.finetune.review_workflow import VALID_REVIEW_STATUSES, screen_example_quality

DATA_DIR = _REPO_ROOT / "jobs" / "finetune" / "data"
EVAL_DIR = _REPO_ROOT / "eval" / "labelled_set"
OUTPUTS_DIR = _REPO_ROOT / "jobs" / "finetune" / "outputs"


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _valid_iso(ts: Any) -> bool:
    if not ts or not str(ts).strip():
        return False
    try:
        datetime.fromisoformat(str(ts).strip())
        return True
    except ValueError:
        return False


def is_genuinely_human_reviewed(row: dict[str, Any]) -> bool:
    """Strict verification: only explicitly approved rows with reviewer + valid timestamp count."""
    return (
        row.get("human_reviewed") is True
        and row.get("review_status") == "approved"
        and bool(str(row.get("reviewer") or "").strip())
        and _valid_iso(row.get("reviewed_at"))
    )


def audit_dataset(
    data_dir: Path = DATA_DIR,
    eval_dir: Path = EVAL_DIR,
    outputs_dir: Path = OUTPUTS_DIR,
) -> dict[str, Any]:
    full = _load_jsonl(data_dir / "dataset_full.jsonl")
    train = _load_jsonl(data_dir / "train.jsonl")
    val = _load_jsonl(data_dir / "val.jsonl")

    train_ideas = {str(r["idea_id"]) for r in train}
    val_ideas = {str(r["idea_id"]) for r in val}
    idea_overlap = sorted(train_ideas & val_ideas)

    eval_ideas: set[str] = set()
    if eval_dir.is_dir():
        for p in eval_dir.glob("*.jsonl"):
            for obj in _load_jsonl(p):
                if "idea_id" in obj:
                    eval_ideas.add(str(obj["idea_id"]))
    eval_overlap = sorted((train_ideas | val_ideas) & eval_ideas)

    dim_counts = Counter(str(r["dimension"]) for r in full)
    level_counts = Counter(int(r["score_level"]) for r in full)
    cells = {(str(r["dimension"]), int(r["score_level"])) for r in full}
    rubric_versions = sorted({str(r.get("rubric_version")) for r in full})

    # Review & origin audit (never infer human review from generator boolean)
    status_counts: Counter[str] = Counter()
    origin_counts: Counter[str] = Counter()
    metadata_errors: list[dict[str, str]] = []
    genuine_reviewed: list[dict[str, Any]] = []
    invalid_evidence_rows = 0
    empty_evidence_rows = 0
    flag_counts: Counter[str] = Counter()
    flagged_examples = 0

    for row in full:
        eid = str(row.get("example_id", ""))
        origin = str(row.get("example_origin") or "unknown")
        origin_counts[origin] += 1

        r_status = str(row.get("review_status") or "pending")
        status_counts[r_status] += 1
        if r_status not in VALID_REVIEW_STATUSES:
            metadata_errors.append({"example_id": eid, "error": f"invalid review_status '{r_status}'"})

        # Check integrity on claims of human review
        if row.get("human_reviewed") is True or row.get("hand_checked") is True:
            if r_status != "approved":
                metadata_errors.append(
                    {"example_id": eid, "error": f"marked reviewed with review_status='{r_status}'"}
                )
            if not str(row.get("reviewer") or "").strip():
                metadata_errors.append({"example_id": eid, "error": "marked reviewed without reviewer"})
            if not _valid_iso(row.get("reviewed_at")):
                metadata_errors.append({"example_id": eid, "error": "marked reviewed without valid reviewed_at"})

        if r_status != "pending" and (
            not str(row.get("reviewer") or "").strip() or not _valid_iso(row.get("reviewed_at"))
        ):
            metadata_errors.append(
                {"example_id": eid, "error": f"review_status='{r_status}' missing reviewer or reviewed_at"}
            )

        if is_genuinely_human_reviewed(row):
            genuine_reviewed.append(row)

        allowed = set(row.get("allowed_evidence_ids") or [])
        cited = [str(x) for x in ((row.get("gold") or {}).get("evidence_ids") or [])]
        if not cited:
            empty_evidence_rows += 1
        elif any(c not in allowed for c in cited):
            invalid_evidence_rows += 1

        flags = screen_example_quality(row)
        if flags:
            flagged_examples += 1
            for fl in flags:
                flag_counts[fl] += 1

    size_ok = len(full) >= 300
    review_ok = len(genuine_reviewed) >= 60 and len(metadata_errors) == 0
    rubric_ok = len(dim_counts) == 6 and len(level_counts) == 6 and len(cells) == 36
    split_ok = len(idea_overlap) == 0 and len(eval_overlap) == 0
    evidence_ok = invalid_evidence_rows == 0 and empty_evidence_rows == 0
    has_trained_model = (outputs_dir / "run_settings.json").is_file()

    return {
        "dataset_size_compliance": {
            "required_minimum": 300,
            "total_examples": len(full),
            "train_examples": len(train),
            "val_examples": len(val),
            "unique_ideas": len(train_ideas | val_ideas),
            "compliant": size_ok,
        },
        "human_review_compliance": {
            "required_minimum": 60,
            "genuine_human_reviewed_count": len(genuine_reviewed),
            "status_breakdown": {
                "approved": status_counts.get("approved", 0),
                "pending": status_counts.get("pending", 0),
                "rejected": status_counts.get("rejected", 0),
                "needs_correction": status_counts.get("needs_correction", 0),
            },
            "example_origins": dict(sorted(origin_counts.items())),
            "synthetic_calibration_count": origin_counts.get("synthetic_calibration", 0),
            "synthetic_scenario_count": origin_counts.get("synthetic_scenario", 0),
            "metadata_integrity_errors_count": len(metadata_errors),
            "metadata_integrity_errors": metadata_errors[:10],
            "compliant": review_ok,
        },
        "rubric_coverage": {
            "dimensions_covered": sorted(dim_counts.keys()),
            "dimension_counts": dict(sorted(dim_counts.items())),
            "score_levels_covered": sorted(level_counts.keys()),
            "score_level_counts": {str(k): v for k, v in sorted(level_counts.items())},
            "dimension_score_cells_covered": len(cells),
            "rubric_versions_used": rubric_versions,
            "compliant": rubric_ok,
        },
        "split_isolation": {
            "train_idea_count": len(train_ideas),
            "val_idea_count": len(val_ideas),
            "val_idea_share": round(len(val_ideas) / max(1, len(train_ideas) + len(val_ideas)), 4),
            "train_val_idea_overlap_count": len(idea_overlap),
            "eval_set_idea_overlap_count": len(eval_overlap),
            "compliant": split_ok,
        },
        "evidence_id_validity": {
            "invalid_evidence_rows": invalid_evidence_rows,
            "empty_evidence_rows": empty_evidence_rows,
            "compliant": evidence_ok,
            "note": "Syntactic evidence_id allow-list membership only; semantic relevance requires human review.",
        },
        "quality_screening_summary": {
            "flagged_examples_count": flagged_examples,
            "flag_counts": dict(sorted(flag_counts.items())),
        },
        "model_training_status": {
            "status": "completed" if has_trained_model else "pending",
            "training_artifact_present": has_trained_model,
            "note": "GPU training via train_lora.py / finetune_colab.ipynb has not been executed locally (no GPU)."
            if not has_trained_model
            else "Recorded training artifact found.",
        },
        "overall_dataset_and_review_compliance": all([size_ok, review_ok, rubric_ok, split_ok, evidence_ok]),
    }


if __name__ == "__main__":
    rep = audit_dataset()
    (DATA_DIR / "dataset_audit.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps(rep, indent=2))
