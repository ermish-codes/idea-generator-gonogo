"""Genuine human-review workflow and automated quality screening for M10t dataset.

Exports >=60 balanced examples across all 6 dimensions and 0-5 score levels to
review_worksheet.csv / review_worksheet.json with review_status='pending'.
Rejects incomplete approvals missing reviewer identity or ISO-8601 timestamp.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

DATA_DIR = _REPO_ROOT / "jobs" / "finetune" / "data"
REVIEWS_DIR = _REPO_ROOT / "jobs" / "finetune" / "reviews"
VALID_REVIEW_STATUSES = frozenset({"pending", "approved", "rejected", "needs_correction"})

_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
        "have", "has", "not", "but", "into", "using", "across", "based", "against",
        "grounded", "scored", "project", "synthetic", "calibration", "scenario", "anchor",
    }
)
_POS_TERMS = ("strong", "ideal", "excellent", "compelling", "widespread", "exceptional")
_NEG_TERMS = ("impossible", "critical", "trivial", "unmitigated", "breach", "never", "zero")


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _validate_iso_timestamp(value: str | None) -> bool:
    if not value or not str(value).strip():
        return False
    try:
        datetime.fromisoformat(str(value).strip())
        return True
    except ValueError:
        return False


def screen_example_quality(row: dict[str, Any]) -> list[str]:
    """Flag potential rubric/rationale/citation issues for human reviewers."""
    flags: list[str] = []
    idea_text = str(row.get("idea_text") or "")
    gold = row.get("gold") or {}
    reason = str(gold.get("reason") or "")
    score = float(gold.get("score", row.get("score_level", 0)))
    dim = str(row.get("dimension") or "")
    ev_quotes = row.get("evidence_quotes") or []
    ev_text = " ".join(str(item.get("quote") or "") for item in ev_quotes)

    if row.get("example_origin") == "synthetic_calibration" or "calibration scenario" in idea_text.lower():
        flags.append("GENERIC_SYNTHETIC_SCENARIO")

    # Check if score 0 cites live launched/pain cards that may contradict score=0
    if score == 0.0 and dim in ("demand_pain", "differentiation", "competition") and ev_quotes:
        flags.append("ZERO_SCORE_WITH_POSITIVE_EVIDENCE")

    # Token overlap between (idea + reason) and cited evidence quotes
    idea_tokens = set(_TOKEN_RE.findall(f"{idea_text} {reason}".lower())) - _STOPWORDS
    ev_tokens = set(_TOKEN_RE.findall(ev_text.lower())) - _STOPWORDS
    if ev_quotes and len(idea_tokens & ev_tokens) < 2:
        flags.append("LOW_EVIDENCE_OVERLAP")

    reason_low = reason.lower()
    if score <= 1.0 and any(term in reason_low for term in _POS_TERMS):
        flags.append("RATIONALE_SCORE_MISMATCH")
    if score >= 4.0 and any(term in reason_low for term in _NEG_TERMS):
        flags.append("RATIONALE_SCORE_MISMATCH")

    return flags


def _select_stratified_scenarios(
    scenario_rows: list[dict[str, Any]],
    train_ids: set[str],
    target_total: int,
) -> list[dict[str, Any]]:
    """Select stratified synthetic_scenario rows balanced across dimensions, score levels 0-5, and train/val."""
    by_dim: dict[str, list[dict[str, Any]]] = {}
    for row in scenario_rows:
        if row.get("example_origin") != "synthetic_scenario":
            continue
        by_dim.setdefault(str(row["dimension"]), []).append(row)

    dimensions = sorted(by_dim.keys())
    if not dimensions:
        raise ValueError("No synthetic_scenario examples found for review sampling")

    per_dim, remainder = divmod(target_total, len(dimensions))
    selected: list[dict[str, Any]] = []

    for idx, dim in enumerate(dimensions):
        quota = per_dim + (1 if idx < remainder else 0)
        dim_rows = by_dim[dim]
        if len(dim_rows) < quota:
            raise ValueError(
                f"Insufficient synthetic_scenario examples for dimension {dim}: {len(dim_rows)} < {quota}"
            )

        # Bucket by integer score level 0-5, interleaving train and val deterministically.
        score_queues: dict[int, list[dict[str, Any]]] = {}
        for level in range(6):
            level_rows = sorted(
                (
                    r
                    for r in dim_rows
                    if round(float((r.get("gold") or {}).get("score", r.get("score_level", 0)))) == level
                ),
                key=lambda r: str(r["example_id"]),
            )
            tr_rows = [r for r in level_rows if str(r["example_id"]) in train_ids]
            val_rows = [r for r in level_rows if str(r["example_id"]) not in train_ids]
            interleaved: list[dict[str, Any]] = []
            for pair_idx in range(max(len(tr_rows), len(val_rows))):
                if pair_idx < len(tr_rows):
                    interleaved.append(tr_rows[pair_idx])
                if pair_idx < len(val_rows):
                    interleaved.append(val_rows[pair_idx])
            if interleaved:
                score_queues[level] = interleaved

        dim_selected: list[dict[str, Any]] = []
        active_levels = sorted(score_queues.keys())
        while len(dim_selected) < quota and active_levels:
            next_levels: list[int] = []
            for level in active_levels:
                if len(dim_selected) >= quota:
                    next_levels.append(level)
                    continue
                queue = score_queues[level]
                if queue:
                    dim_selected.append(queue.pop(0))
                if queue:
                    next_levels.append(level)
            active_levels = next_levels

        selected.extend(dim_selected)

    return selected


def export_review_worksheet(
    data_dir: Path = DATA_DIR,
    out_dir: Path = REVIEWS_DIR,
    sample_size: int = 60,
) -> dict[str, Any]:
    """Generate CSV, JSON, and suspicious-examples Markdown report for genuine human review."""
    full_rows = _load_jsonl(data_dir / "dataset_full.jsonl")
    train_ids = {str(r["example_id"]) for r in _load_jsonl(data_dir / "train.jsonl")}

    scenario_rows = [r for r in full_rows if r.get("example_origin") == "synthetic_scenario"]
    selected = _select_stratified_scenarios(
        scenario_rows=scenario_rows,
        train_ids=train_ids,
        target_total=max(60, sample_size),
    )

    worksheet_items: list[dict[str, Any]] = []
    flag_counts: Counter[str] = Counter()

    for row in selected:
        flags = screen_example_quality(row)
        for fl in flags:
            flag_counts[fl] += 1
        gold = row.get("gold") or {}
        ev_quotes = row.get("evidence_quotes") or []
        worksheet_items.append(
            {
                "example_id": str(row["example_id"]),
                "idea_id": str(row["idea_id"]),
                "split": "train" if row["example_id"] in train_ids else "val",
                "example_origin": str(row.get("example_origin") or "unknown"),
                "dimension": str(row["dimension"]),
                "rubric_version": str(row["rubric_version"]),
                "gold_score": float(gold.get("score", row.get("score_level", 0))),
                "rubric_anchor": str(row.get("rubric_anchor") or ""),
                "idea_text": str(row.get("idea_text") or ""),
                "cited_evidence_ids": "; ".join(str(x) for x in gold.get("evidence_ids", [])),
                "cited_evidence_quotes": " | ".join(
                    f"[{item.get('evidence_id')}] {item.get('quote', '')[:140]}"
                    for item in ev_quotes
                ),
                "gold_reason": str(gold.get("reason") or ""),
                "quality_flags": "; ".join(flags) if flags else "NONE",
                "review_status": str(row.get("review_status") or "pending"),
                "reviewer": str(row.get("reviewer") or ""),
                "reviewed_at": str(row.get("reviewed_at") or ""),
                "corrected_score": "",
                "corrected_rationale": "",
                "corrected_evidence_ids": "",
                "review_notes": str(row.get("review_notes") or ""),
            }
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "review_worksheet.csv"
    fieldnames = list(worksheet_items[0].keys()) if worksheet_items else []
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(worksheet_items)

    json_path = out_dir / "review_worksheet.json"
    json_path.write_text(json.dumps(worksheet_items, indent=2), encoding="utf-8")

    # Write human-attention summary for suspicious items (Requirement 4)
    suspicious_lines = [
        "# M10t Synthetic Scenario Quality Screening Report",
        "",
        "Generated automatically by `jobs/finetune/review_workflow.py`. **No examples are auto-approved.**",
        "A real human reviewer must inspect and update `review_status` (`approved`, `rejected`, or `needs_correction`),",
        "`reviewer`, and ISO-8601 `reviewed_at` inside `jobs/finetune/reviews/review_worksheet.csv`.",
        "",
        f"- **Selected for review:** {len(worksheet_items)} synthetic scenario examples (0 calibration examples; stratified across all 6 dimensions and score levels 0-5)",
        f"- **Total flagged items:** {sum(1 for x in worksheet_items if x['quality_flags'] != 'NONE')}",
        "",
        "## Quality Flag Counts",
        "",
        "| Flag | Count | Why Human Attention Is Needed |",
        "|---|---:|---|",
        f"| `GENERIC_SYNTHETIC_SCENARIO` | {flag_counts.get('GENERIC_SYNTHETIC_SCENARIO', 0)} | Idea description uses templated anchor wording instead of a concrete real product pitch |",
        f"| `ZERO_SCORE_WITH_POSITIVE_EVIDENCE` | {flag_counts.get('ZERO_SCORE_WITH_POSITIVE_EVIDENCE', 0)} | Score is 0.0 despite citing real KB evidence cards containing active products/threads |",
        f"| `LOW_EVIDENCE_OVERLAP` | {flag_counts.get('LOW_EVIDENCE_OVERLAP', 0)} | Cited KB card text has < 2 domain keywords overlapping the idea + rationale |",
        f"| `RATIONALE_SCORE_MISMATCH` | {flag_counts.get('RATIONALE_SCORE_MISMATCH', 0)} | Rationale wording polarity may conflict with assigned numeric score |",
        "",
        "## Sample Suspicious Examples Requiring Review",
        "",
        "| Example ID | Dim | Score | Flags | Idea Snippet | Cited Evidence Snippet |",
        "|---|---|---:|---|---|---|",
    ]
    for item in [x for x in worksheet_items if x["quality_flags"] != "NONE"][:18]:
        suspicious_lines.append(
            f"| `{item['example_id']}` | {item['dimension']} | {item['gold_score']:.1f} | "
            f"`{item['quality_flags']}` | {item['idea_text'][:55]}... | {item['cited_evidence_quotes'][:65]}... |"
        )
    (out_dir / "suspicious_examples.md").write_text("\n".join(suspicious_lines) + "\n", encoding="utf-8")

    return {
        "worksheet_csv": str(csv_path),
        "worksheet_json": str(json_path),
        "suspicious_report": str(out_dir / "suspicious_examples.md"),
        "selected_count": len(worksheet_items),
        "flagged_count": sum(1 for x in worksheet_items if x["quality_flags"] != "NONE"),
        "flag_counts": dict(sorted(flag_counts.items())),
    }


def _parse_evidence_ids_field(raw: Any, example_id: str) -> list[str] | None:
    if raw is None:
        return None
    if isinstance(raw, list):
        items = [str(x).strip() for x in raw if str(x).strip()]
        if not items and len(raw) > 0:
            raise ValueError(f"corrected_evidence_ids is empty after stripping for '{example_id}'")
        return items or None
    text = str(raw).strip()
    if not text:
        return None
    parts = [p.strip() for p in re.split(r"[;,]", text) if p.strip()]
    if not parts:
        raise ValueError(f"corrected_evidence_ids cannot be parsed for '{example_id}'")
    return parts


def apply_reviews(
    data_dir: Path = DATA_DIR,
    worksheet_path: Path = REVIEWS_DIR / "review_worksheet.csv",
) -> dict[str, Any]:
    """Validate completed human reviews from CSV/JSON and update dataset targets consistently."""
    if worksheet_path.suffix.lower() == ".json":
        review_rows = json.loads(worksheet_path.read_text(encoding="utf-8"))
    else:
        with worksheet_path.open("r", encoding="utf-8", newline="") as fh:
            review_rows = list(csv.DictReader(fh))

    reviews_by_id: dict[str, dict[str, Any]] = {}
    for rev in review_rows:
        eid = str(rev.get("example_id") or "").strip()
        if not eid:
            raise ValueError("Worksheet row is missing example_id")
        if eid in reviews_by_id:
            raise ValueError(f"Duplicate example_id in review worksheet: '{eid}'")

        r_status = str(rev.get("review_status") or "pending").strip().lower()
        reviewer = str(rev.get("reviewer") or "").strip() or None
        reviewed_at = str(rev.get("reviewed_at") or "").strip() or None
        notes = str(rev.get("review_notes") or "").strip() or None
        raw_corr = str(rev.get("corrected_score") or "").strip()
        raw_rat = rev.get("corrected_rationale")
        if raw_rat is None:
            raw_rat = rev.get("corrected_reason")
        corrected_rationale = str(raw_rat or "").strip() or None
        corrected_evidence_ids = _parse_evidence_ids_field(rev.get("corrected_evidence_ids"), eid)

        if r_status not in VALID_REVIEW_STATUSES:
            raise ValueError(f"Invalid review_status '{r_status}' for example '{eid}'")
        if r_status != "pending":
            if not reviewer:
                raise ValueError(f"Review '{r_status}' for '{eid}' requires non-empty reviewer identity")
            if not _validate_iso_timestamp(reviewed_at):
                raise ValueError(f"Review '{r_status}' for '{eid}' requires valid ISO-8601 reviewed_at")

        corrected_score: float | None = None
        if raw_corr:
            corrected_score = float(raw_corr)
            if not (0.0 <= corrected_score <= 5.0):
                raise ValueError(f"corrected_score out of range [0, 5] for '{eid}': {corrected_score}")

        reviews_by_id[eid] = {
            "review_status": r_status,
            "human_reviewed": (r_status == "approved" and reviewer is not None and reviewed_at is not None),
            "reviewer": reviewer,
            "reviewed_at": reviewed_at,
            "review_notes": notes,
            "corrected_score": corrected_score,
            "corrected_rationale": corrected_rationale,
            "corrected_evidence_ids": corrected_evidence_ids,
        }

    # Load all splits first so validation is atomic before writing any file
    split_files = ("dataset_full.jsonl", "train.jsonl", "val.jsonl")
    loaded: dict[str, list[dict[str, Any]]] = {
        name: _load_jsonl(data_dir / name) for name in split_files
    }

    dataset_ids = {str(row["example_id"]) for row in loaded["dataset_full.jsonl"]}
    unknown_ids = sorted(set(reviews_by_id) - dataset_ids)
    if unknown_ids:
        raise ValueError(f"Unknown example_id entries in review worksheet: {unknown_ids}")

    counts: Counter[str] = Counter()
    updated_splits: dict[str, list[dict[str, Any]]] = {}

    for split_name, rows in loaded.items():
        updated: list[dict[str, Any]] = []
        for row in rows:
            eid = str(row["example_id"])
            upd = reviews_by_id.get(eid)
            if upd:
                row["review_status"] = upd["review_status"]
                row["human_reviewed"] = upd["human_reviewed"]
                row["reviewer"] = upd["reviewer"]
                row["reviewed_at"] = upd["reviewed_at"]
                row["review_notes"] = upd["review_notes"]

                if upd["review_status"] == "approved":
                    gold = dict(row.get("gold") or {})
                    if upd["corrected_score"] is not None:
                        gold["score"] = upd["corrected_score"]
                        row["score_level"] = round(upd["corrected_score"])
                    if upd["corrected_rationale"] is not None:
                        gold["reason"] = upd["corrected_rationale"]
                    if upd["corrected_evidence_ids"] is not None:
                        allowed = set(row.get("allowed_evidence_ids") or [])
                        disallowed = [x for x in upd["corrected_evidence_ids"] if x not in allowed]
                        if disallowed:
                            raise ValueError(
                                f"Disallowed corrected_evidence_ids for '{eid}' not in allowed_evidence_ids: {disallowed}"
                            )
                        gold["evidence_ids"] = list(upd["corrected_evidence_ids"])

                    # Validate final approved gold fields
                    final_score = float(gold.get("score", -1))
                    if not (0.0 <= final_score <= 5.0):
                        raise ValueError(f"Invalid final score on approved example '{eid}': {final_score}")
                    if not str(gold.get("reason") or "").strip():
                        raise ValueError(f"Approved example '{eid}' must have non-empty rationale")
                    final_ev = [str(x).strip() for x in (gold.get("evidence_ids") or []) if str(x).strip()]
                    allowed_all = set(row.get("allowed_evidence_ids") or [])
                    if not final_ev or any(x not in allowed_all for x in final_ev):
                        raise ValueError(f"Approved example '{eid}' has invalid or empty evidence_ids: {final_ev}")

                    row["gold"] = gold
                    row["completion"] = json.dumps(gold, ensure_ascii=False)
                    messages = list(row.get("messages") or [])
                    assistant_updated = False
                    for msg in messages:
                        if msg.get("role") == "assistant":
                            msg["content"] = row["completion"]
                            assistant_updated = True
                    if not assistant_updated:
                        raise ValueError(f"Example '{eid}' is missing an assistant message in messages")
                    row["messages"] = messages

            if split_name == "dataset_full.jsonl":
                counts[str(row.get("review_status", "pending"))] += 1
            updated.append(row)
        updated_splits[split_name] = updated

    for split_name, updated_rows in updated_splits.items():
        _write_jsonl(data_dir / split_name, updated_rows)

    return {"applied_reviews": len(reviews_by_id), "status_counts": dict(counts)}


def main() -> None:
    parser = argparse.ArgumentParser(description="M10t human review worksheet & application tool")
    sub = parser.add_subparsers(dest="cmd", required=True)
    exp = sub.add_parser("export", help="Export review worksheet CSV/JSON and suspicious report")
    exp.add_argument("--data-dir", type=Path, default=DATA_DIR)
    exp.add_argument("--out-dir", type=Path, default=REVIEWS_DIR)
    exp.add_argument("--sample-size", type=int, default=60)

    app_cmd = sub.add_parser("apply", help="Validate and apply completed human reviews")
    app_cmd.add_argument("--data-dir", type=Path, default=DATA_DIR)
    app_cmd.add_argument("--worksheet", type=Path, default=REVIEWS_DIR / "review_worksheet.csv")

    args = parser.parse_args()
    if args.cmd == "export":
        print(json.dumps(export_review_worksheet(args.data_dir, args.out_dir, args.sample_size), indent=2))
    else:
        print(json.dumps(apply_reviews(args.data_dir, args.worksheet), indent=2))


if __name__ == "__main__":
    main()
