"""Unit tests for M10t fine-tuning dataset builder, split isolation, and evaluation metrics."""

from __future__ import annotations

import json
from pathlib import Path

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
    format_markdown_table,
)


def test_dataset_meets_size_handchecked_dimensions_levels_and_zero_leakage(tmp_path: Path) -> None:
    summary = build_and_save_dataset(out_dir=tmp_path, seed=42)

    assert summary["total_examples"] >= 300
    assert summary["hand_checked_count"] >= 60
    assert sorted(summary["dimensions"]) == sorted(ALL_DIMENSIONS)
    assert summary["score_levels"] == [0, 1, 2, 3, 4, 5]

    train_rows = [json.loads(line) for line in (tmp_path / "train.jsonl").read_text(encoding="utf-8").splitlines()]
    val_rows = [json.loads(line) for line in (tmp_path / "val.jsonl").read_text(encoding="utf-8").splitlines()]

    train_ideas = {r["idea_id"] for r in train_rows}
    val_ideas = {r["idea_id"] for r in val_rows}
    assert not (train_ideas & val_ideas), "idea_id leaked between train and val splits"
    ratio_val = len(val_ideas) / (len(train_ideas) + len(val_ideas))
    assert 0.15 <= ratio_val <= 0.25

    # Ensure zero overlap with Member 2 eval labelled set
    eval_path = Path("eval/labelled_set/member2_ideas.jsonl")
    eval_ideas = {json.loads(line)["idea_id"] for line in eval_path.read_text(encoding="utf-8").splitlines() if line.strip()}
    assert not (eval_ideas & (train_ideas | val_ideas))

    # Verify all 6 official YAML rubrics are reflected in dataset and audit passes cleanly
    rep = audit_dataset(data_dir=tmp_path)
    assert rep["dimension_score_cells_covered"] == 36
    assert rep["train_val_idea_overlap_count"] == 0
    assert rep["eval_set_idea_overlap_count"] == 0
    assert rep["hand_checked_unique_cards_cited"] >= 6
    assert "feasibility@v3" in rep["rubric_versions_used"]
    assert "risk@v3" in rep["rubric_versions_used"]
    assert "learning@v3" in rep["rubric_versions_used"]

    # Every row cites allowed real evidence_ids
    for row in train_rows[:30]:
        allowed = set(row["allowed_evidence_ids"])
        cited = set(row["gold"]["evidence_ids"])
        assert cited
        assert cited.issubset(allowed)


def test_split_by_idea_groups_all_dimensions_together() -> None:
    rows = [
        {"idea_id": f"i{idx}", "dimension": dim}
        for idx in range(10)
        for dim in ("demand_pain", "competition", "risk")
    ]
    tr, va = split_by_idea(rows, val_ratio=0.2, seed=7)
    assert {r["idea_id"] for r in tr}.isdisjoint({r["idea_id"] for r in va})
    assert len(va) == 6  # 2 ideas * 3 dimensions


def test_evaluate_predictions_metrics_and_failure_detection() -> None:
    base_preds = [
        ModelPrediction("ex1", "demand_pain", 4.0, "not json", ["c1#c0"], "demand_pain@v3", 120.0, "base", 0.0),
        ModelPrediction(
            "ex2",
            "risk",
            1.0,
            '{"score": 4.0, "confidence": 0.7, "evidence_ids": ["fake#c0"], "reason": "bad id"}',
            ["c2#c0"],
            "risk@v1",
            130.0,
            "base",
            0.0,
        ),
    ]
    ft_preds = [
        ModelPrediction(
            "ex1",
            "demand_pain",
            4.0,
            '{"score": 4.0, "confidence": 0.9, "evidence_ids": ["c1#c0"], "reason": "accurate"}',
            ["c1#c0"],
            "demand_pain@v3",
            95.0,
            "ft",
            0.0,
        ),
        # Failure case where fine-tuned hallucinated a wrong risk score (3.0 vs 1.0)
        ModelPrediction(
            "ex2",
            "risk",
            1.0,
            '{"score": 3.0, "confidence": 0.8, "evidence_ids": ["c2#c0"], "reason": "missed privacy risk"}',
            ["c2#c0"],
            "risk@v1",
            98.0,
            "ft",
            0.0,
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
        ),
        ModelPrediction(
            "ex2",
            "risk",
            1.0,
            '{"score": 1.0, "confidence": 0.9, "evidence_ids": ["c2#c0"], "reason": "caught risk"}',
            ["c2#c0"],
            "risk@v1",
            410.0,
            "hosted",
            0.001,
        ),
    ]

    r_base = evaluate_predictions(base_preds, "Base 1.5B")
    r_ft = evaluate_predictions(ft_preds, "Fine-tuned 1.5B")
    r_host = evaluate_predictions(hosted_preds, "Hosted LLM")

    assert r_base["valid_json_rate"] == 0.5
    assert r_base["real_evidence_rate"] == 0.0
    assert r_ft["valid_json_rate"] == 1.0
    assert r_ft["real_evidence_rate"] == 1.0
    assert r_ft["mae"] == 1.0
    assert r_host["mae"] == 0.0

    failures = find_failure_cases(r_ft, r_host, r_base)
    assert len(failures) == 1
    assert failures[0]["example_id"] == "ex2"

    md = format_markdown_table([r_base, r_ft, r_host])
    assert "| Fine-tuned 1.5B |" in md
