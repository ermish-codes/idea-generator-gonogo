"""Unit tests for M10t dataset builder, genuine human-review workflow, audit, and evaluator."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from jobs.finetune.audit_dataset import audit_dataset
from jobs.finetune.build_dataset import (
    ALL_DIMENSIONS,
    build_and_save_dataset,
    split_by_idea,
)
from jobs.finetune.evaluate_models import (
    ModelPrediction,
    evaluate_predictions,
    find_failure_cases,
    format_markdown_report,
    format_markdown_table,
)
from jobs.finetune.review_workflow import (
    apply_reviews,
    export_review_worksheet,
    screen_example_quality,
)


def test_generated_dataset_defaults_to_unreviewed_and_covers_all_cells(tmp_path: Path) -> None:
    summary = build_and_save_dataset(out_dir=tmp_path, seed=42)

    assert summary["total_examples"] >= 300
    assert summary["synthetic_calibration_count"] >= 60
    assert summary["human_reviewed_count"] == 0  # never fabricated programmatically
    assert sorted(summary["dimensions"]) == sorted(ALL_DIMENSIONS)
    assert summary["score_levels"] == [0, 1, 2, 3, 4, 5]

    train_rows = [json.loads(line) for line in (tmp_path / "train.jsonl").read_text(encoding="utf-8").splitlines()]
    val_rows = [json.loads(line) for line in (tmp_path / "val.jsonl").read_text(encoding="utf-8").splitlines()]

    # Every generated row starts pending with null reviewer & timestamp
    for row in train_rows[:20] + val_rows[:20]:
        assert row["human_reviewed"] is False
        assert row["review_status"] == "pending"
        assert row["reviewer"] is None
        assert row["reviewed_at"] is None
        assert "hand_checked" not in row

    train_ideas = {r["idea_id"] for r in train_rows}
    val_ideas = {r["idea_id"] for r in val_rows}
    assert not (train_ideas & val_ideas), "idea_id leaked between train and val splits"
    ratio_val = len(val_ideas) / (len(train_ideas) + len(val_ideas))
    assert 0.15 <= ratio_val <= 0.25

    eval_path = Path("eval/labelled_set/member2_ideas.jsonl")
    eval_ideas = {json.loads(line)["idea_id"] for line in eval_path.read_text(encoding="utf-8").splitlines() if line.strip()}
    assert not (eval_ideas & (train_ideas | val_ideas))

    rep = audit_dataset(data_dir=tmp_path)
    assert rep["dataset_size_compliance"]["compliant"] is True
    assert rep["human_review_compliance"]["genuine_human_reviewed_count"] == 0
    assert rep["human_review_compliance"]["compliant"] is False
    assert rep["human_review_compliance"]["synthetic_calibration_count"] == 72
    assert rep["human_review_compliance"]["status_breakdown"]["pending"] == summary["total_examples"]
    assert rep["rubric_coverage"]["dimension_score_cells_covered"] == 36
    assert rep["split_isolation"]["train_val_idea_overlap_count"] == 0
    assert rep["split_isolation"]["eval_set_idea_overlap_count"] == 0
    assert rep["evidence_id_validity"]["compliant"] is True
    assert rep["overall_dataset_and_review_compliance"] is False
    for rv in ("feasibility@v3", "risk@v3", "learning@v3", "demand_pain@v3", "competition@v1", "differentiation@v1"):
        assert rv in rep["rubric_coverage"]["rubric_versions_used"]


def test_review_workflow_counts_only_valid_approvals_and_rejects_incomplete_metadata(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    rev_dir = tmp_path / "reviews"
    build_and_save_dataset(out_dir=data_dir, seed=42)
    exp = export_review_worksheet(data_dir=data_dir, out_dir=rev_dir, sample_size=72)
    assert exp["selected_count"] == 72
    assert (rev_dir / "review_worksheet.csv").is_file()
    assert (rev_dir / "review_worksheet.json").is_file()
    assert (rev_dir / "suspicious_examples.md").is_file()

    # Load worksheet CSV and test:
    # row 0: approved with valid reviewer + timestamp -> counts as 1
    # row 1: rejected with valid reviewer + timestamp -> must NOT count as human_reviewed
    # row 2: needs_correction with valid reviewer + timestamp -> must NOT count
    # remaining rows: pending -> must NOT count
    csv_path = rev_dir / "review_worksheet.csv"
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    rows[0]["review_status"] = "approved"
    rows[0]["reviewer"] = "uswa-reviewer"
    rows[0]["reviewed_at"] = "2026-12-05T17:30:00Z"
    rows[1]["review_status"] = "rejected"
    rows[1]["reviewer"] = "uswa-reviewer"
    rows[1]["reviewed_at"] = "2026-12-05T17:31:00Z"
    rows[1]["review_notes"] = "Score 0 contradicted active evidence"
    rows[2]["review_status"] = "needs_correction"
    rows[2]["reviewer"] = "uswa-reviewer"
    rows[2]["reviewed_at"] = "2026-12-05T17:32:00Z"
    rows[2]["corrected_score"] = "2"

    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    res = apply_reviews(data_dir=data_dir, worksheet_path=csv_path)
    assert res["status_counts"]["approved"] == 1
    assert res["status_counts"]["rejected"] == 1
    assert res["status_counts"]["needs_correction"] == 1

    rep = audit_dataset(data_dir=data_dir)
    assert rep["human_review_compliance"]["genuine_human_reviewed_count"] == 1
    assert rep["human_review_compliance"]["metadata_integrity_errors_count"] == 0
    assert rep["human_review_compliance"]["compliant"] is False

    # Missing reviewer on non-pending status must raise ValueError
    rows[3]["review_status"] = "approved"
    rows[3]["reviewer"] = ""
    rows[3]["reviewed_at"] = "2026-12-05T17:35:00Z"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match="requires non-empty reviewer"):
        apply_reviews(data_dir=data_dir, worksheet_path=csv_path)

    # Missing/invalid timestamp must raise ValueError
    rows[3]["reviewer"] = "uswa-reviewer"
    rows[3]["reviewed_at"] = "not-a-timestamp"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError, match="requires valid ISO-8601"):
        apply_reviews(data_dir=data_dir, worksheet_path=csv_path)


def test_review_corrections_update_gold_completion_and_assistant_messages(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    rev_dir = tmp_path / "reviews"
    build_and_save_dataset(out_dir=data_dir, seed=42)
    export_review_worksheet(data_dir=data_dir, out_dir=rev_dir, sample_size=72)

    csv_path = rev_dir / "review_worksheet.csv"
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        ws_rows = list(csv.DictReader(fh))

    # Pick an entry with >= 2 cited IDs so we can test narrowing to a verified subset ID
    target = next(r for r in ws_rows if ";" in r["cited_evidence_ids"])
    first_allowed_id = target["cited_evidence_ids"].split(";")[0].strip()
    target_eid = target["example_id"]
    target_split_file = "train.jsonl" if target["split"] == "train" else "val.jsonl"

    target["review_status"] = "approved"
    target["reviewer"] = "uswa-reviewer"
    target["reviewed_at"] = "2026-12-05T18:05:00Z"
    target["corrected_score"] = "3.5"
    target["corrected_rationale"] = f"Human-adjusted score citing only verified evidence {first_allowed_id}."
    target["corrected_evidence_ids"] = first_allowed_id

    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(ws_rows[0].keys()))
        writer.writeheader()
        writer.writerows(ws_rows)

    res = apply_reviews(data_dir=data_dir, worksheet_path=csv_path)
    assert res["status_counts"]["approved"] == 1

    # Verify dataset_full.jsonl AND the split file (train.jsonl / val.jsonl) both updated messages[-1]
    for fname in ("dataset_full.jsonl", target_split_file):
        rows = [json.loads(line) for line in (data_dir / fname).read_text(encoding="utf-8").splitlines()]
        updated_row = next(r for r in rows if r["example_id"] == target_eid)
        assert updated_row["human_reviewed"] is True
        assert updated_row["score_level"] == 4
        assert updated_row["gold"]["score"] == 3.5
        assert updated_row["gold"]["reason"] == target["corrected_rationale"]
        assert updated_row["gold"]["evidence_ids"] == [first_allowed_id]
        assert json.loads(updated_row["completion"]) == updated_row["gold"]

        assistant_msgs = [m for m in updated_row["messages"] if m["role"] == "assistant"]
        assert len(assistant_msgs) == 1
        assert assistant_msgs[0]["content"] == updated_row["completion"]
        parsed_assistant = json.loads(assistant_msgs[0]["content"])
        assert parsed_assistant["score"] == 3.5
        assert parsed_assistant["reason"] == target["corrected_rationale"]
        assert parsed_assistant["evidence_ids"] == [first_allowed_id]

    # Disallowed corrected_evidence_ids (outside allowed_evidence_ids) must fail validation cleanly
    target["corrected_evidence_ids"] = "fabricated_card#c0"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(ws_rows[0].keys()))
        writer.writeheader()
        writer.writerows(ws_rows)
    with pytest.raises(ValueError, match="Disallowed corrected_evidence_ids"):
        apply_reviews(data_dir=data_dir, worksheet_path=csv_path)


def test_apply_reviews_rejects_duplicate_and_unknown_example_ids(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    rev_dir = tmp_path / "reviews"
    build_and_save_dataset(out_dir=data_dir, seed=42)
    export_review_worksheet(data_dir=data_dir, out_dir=rev_dir, sample_size=72)

    csv_path = rev_dir / "review_worksheet.csv"
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        ws_rows = list(csv.DictReader(fh))

    # Duplicate example_id
    dup_rows = [*ws_rows, dict(ws_rows[0])]
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(ws_rows[0].keys()))
        writer.writeheader()
        writer.writerows(dup_rows)
    with pytest.raises(ValueError, match="Duplicate example_id"):
        apply_reviews(data_dir=data_dir, worksheet_path=csv_path)

    # Unknown example_id
    unk_row = dict(ws_rows[0])
    unk_row["example_id"] = "ex_unknown_does_not_exist"
    unk_rows = [*ws_rows, unk_row]
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(ws_rows[0].keys()))
        writer.writeheader()
        writer.writerows(unk_rows)
    with pytest.raises(ValueError, match="Unknown example_id"):
        apply_reviews(data_dir=data_dir, worksheet_path=csv_path)


def test_export_worksheet_selects_60_stratified_scenarios_and_zero_calibration(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    rev_dir = tmp_path / "reviews"
    build_and_save_dataset(out_dir=data_dir, seed=42)

    exp = export_review_worksheet(data_dir=data_dir, out_dir=rev_dir)
    assert exp["selected_count"] == 60

    ws_rows = json.loads((rev_dir / "review_worksheet.json").read_text(encoding="utf-8"))
    with (rev_dir / "review_worksheet.csv").open("r", encoding="utf-8", newline="") as fh:
        csv_rows = list(csv.DictReader(fh))

    assert len(ws_rows) == 60
    assert len(csv_rows) == 60
    assert [r["example_id"] for r in ws_rows] == [r["example_id"] for r in csv_rows]

    # Calibration examples must stay strictly separate.
    assert all(r["example_origin"] == "synthetic_scenario" for r in ws_rows)
    assert sum(1 for r in ws_rows if r["example_origin"] == "synthetic_calibration") == 0

    # Exactly 10 examples per dimension across all 6 dimensions.
    dim_counts: dict[str, int] = {}
    for row in ws_rows:
        dim = row["dimension"]
        dim_counts[dim] = dim_counts.get(dim, 0) + 1
    assert sorted(dim_counts.keys()) == sorted(ALL_DIMENSIONS)
    assert all(count == 10 for count in dim_counts.values())

    # Include both train and val splits, spread score levels within each dimension, and preserve pending status.
    splits = {r["split"] for r in ws_rows}
    assert splits == {"train", "val"}
    for dim in ALL_DIMENSIONS:
        dim_rows = [r for r in ws_rows if r["dimension"] == dim]
        dim_splits = {r["split"] for r in dim_rows}
        assert dim_splits == {"train", "val"}
        level_counts: dict[int, int] = {}
        for r in dim_rows:
            lvl = round(float(r["gold_score"]))
            level_counts[lvl] = level_counts.get(lvl, 0) + 1
        assert max(level_counts.values()) - min(level_counts.values()) <= 1

    assert all(r["review_status"] == "pending" for r in ws_rows)
    assert all(r["reviewer"] == "" and r["reviewed_at"] == "" for r in ws_rows)


def test_audit_catches_tampered_or_incomplete_review_metadata(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    build_and_save_dataset(out_dir=data_dir, seed=42)
    full_path = data_dir / "dataset_full.jsonl"
    rows = [json.loads(line) for line in full_path.read_text(encoding="utf-8").splitlines()]
    # Simulate forged boolean without status/reviewer/timestamp
    rows[0]["human_reviewed"] = True
    rows[0]["review_status"] = "pending"
    full_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    rep = audit_dataset(data_dir=data_dir)
    assert rep["human_review_compliance"]["genuine_human_reviewed_count"] == 0
    assert rep["human_review_compliance"]["metadata_integrity_errors_count"] >= 1


def test_quality_screener_flags_suspicious_calibration_items() -> None:
    sample = {
        "example_origin": "synthetic_calibration",
        "dimension": "demand_pain",
        "score_level": 0,
        "idea_text": "Synthetic calibration scenario (demand_pain=0, v1): anchor test",
        "evidence_quotes": [
            {"evidence_id": "card_1#c0", "source": "github", "quote": "Kubernetes CI tool"}
        ],
        "gold": {"score": 0.0, "reason": "No supporting evidence found."},
    }
    flags = screen_example_quality(sample)
    assert "GENERIC_SYNTHETIC_SCENARIO" in flags
    assert "ZERO_SCORE_WITH_POSITIVE_EVIDENCE" in flags
    assert "LOW_EVIDENCE_OVERLAP" in flags


def test_split_by_idea_groups_all_dimensions_together() -> None:
    rows = [
        {"idea_id": f"i{idx}", "dimension": dim}
        for idx in range(10)
        for dim in ("demand_pain", "competition", "risk")
    ]
    tr, va = split_by_idea(rows, val_ratio=0.2, seed=7)
    assert {r["idea_id"] for r in tr}.isdisjoint({r["idea_id"] for r in va})
    assert len(va) == 6


def test_evaluate_predictions_separates_http_errors_and_labels_estimated_costs() -> None:
    base_preds = [
        ModelPrediction("ex1", "demand_pain", 4.0, "not json", ["c1#c0"], "demand_pain@v3", 120.0, "base", 0.0, False),
        # Failed HTTP request must not distort latency or look like model JSON output
        ModelPrediction(
            "ex2",
            "risk",
            1.0,
            "",
            ["c2#c0"],
            "risk@v3",
            latency_ms=None,
            model_name="base",
            estimated_cost_usd=0.0,
            cost_is_estimated=False,
            http_error=True,
            error_detail="Connection refused",
        ),
    ]
    ft_preds = [
        ModelPrediction(
            "ex1",
            "demand_pain",
            4.0,
            # Mixed valid + disallowed evidence ID must fail strict validation
            '{"score": 4.0, "confidence": 0.9, "evidence_ids": ["c1#c0", "hallucinated#c0"], "reason": "mixed"}',
            ["c1#c0"],
            "demand_pain@v3",
            95.0,
            "ft",
            0.0,
            False,
        ),
        ModelPrediction(
            "ex2",
            "risk",
            1.0,
            '{"score": 3.0, "confidence": 0.8, "evidence_ids": ["c2#c0"], "reason": "missed privacy risk"}',
            ["c2#c0"],
            "risk@v3",
            105.0,
            "ft",
            0.0,
            False,
        ),
    ]
    hosted_preds = [
        ModelPrediction(
            "ex1",
            "demand_pain",
            4.0,
            '{"score": 4.0, "confidence": 0.9, "evidence_ids": ["c1#c0"], "reason": "accurate"}',
            ["c1#c0"],
            "demand_pain@v3",
            420.0,
            "hosted",
            0.001,
            cost_is_estimated=True,
        ),
        ModelPrediction(
            "ex2",
            "risk",
            1.0,
            '{"score": 1.0, "confidence": 0.9, "evidence_ids": ["c2#c0"], "reason": "caught risk"}',
            ["c2#c0"],
            "risk@v3",
            410.0,
            "hosted",
            0.001,
            cost_is_estimated=True,
        ),
    ]

    r_base = evaluate_predictions(base_preds, "Base 1.5B")
    r_ft = evaluate_predictions(ft_preds, "Fine-tuned 1.5B")
    r_host = evaluate_predictions(hosted_preds, "Hosted LLM")

    assert r_base["http_failures"] == 1
    assert r_base["invalid_responses"] == 1
    assert r_base["mean_latency_ms"] == 120.0  # failed HTTP call (latency=None) excluded!
    assert r_base["mae"] is None  # no numeric output parsed

    assert r_ft["valid_json_rate"] == 1.0
    assert r_ft["real_evidence_rate"] == 0.5  # ex1 rejected due to mixed invalid ID
    assert r_ft["invalid_responses"] == 1
    assert r_ft["mean_latency_ms"] == 100.0

    assert r_host["cost_is_estimated"] is True
    assert r_host["pricing_basis"] == "estimated_configured_unit_rate_not_billed_usage"
    assert r_host["estimated_cost_per_100_usd"] == 0.1

    failures = find_failure_cases(r_ft, r_host, r_base)
    assert any(f["example_id"] == "ex1" for f in failures)
    assert any(f["example_id"] == "ex2" for f in failures)

    md = format_markdown_table([r_base, r_ft, r_host])
    assert "Est. Cost / 100 calls" in md
    assert "~$0.1000" in md

    report_md = format_markdown_report(
        {
            "evaluated_at": "2026-12-05T21:00:00Z",
            "comparison_complete": False,
            "markdown_table": md,
            "failure_cases": failures,
        }
    )
    assert "## Failure Cases Where Fine-Tuning Did Not Help" in report_md
    assert "ex1" in report_md


def test_build_dataset_uses_dimension_specific_queries_and_fixed_scenario_queries(tmp_path: Path) -> None:
    from jobs.finetune.build_dataset import _IDEA_SCENARIOS

    by_id = {sc["idea_id"]: sc for sc in _IDEA_SCENARIOS}
    assert "url shortener" in by_id["ft_idea_13"]["query"].lower()
    assert "api gateway" not in by_id["ft_idea_13"]["query"].lower()
    assert "crypto" in by_id["ft_idea_15"]["query"].lower()

    build_and_save_dataset(out_dir=tmp_path, seed=42)
    rows = [json.loads(line) for line in (tmp_path / "dataset_full.jsonl").read_text(encoding="utf-8").splitlines()]
    # Verify scenario examples for the same idea_id+variant retrieve dimension-specific evidence across dimensions
    first_scenario_idea = next(r["idea_id"] for r in rows if r["example_origin"] == "synthetic_scenario")
    sample_dims = {
        r["dimension"]: tuple(r["gold"]["evidence_ids"])
        for r in rows
        if r["idea_id"] == first_scenario_idea
    }
    assert sorted(sample_dims.keys()) == sorted(ALL_DIMENSIONS)
    assert len(set(sample_dims.values())) >= 2
