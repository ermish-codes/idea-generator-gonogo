"""Unit tests for nightly evaluation harness (jobs/evaluation/run_eval.py)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from jobs.evaluation.run_eval import main, run_evaluation
from schemas.labeled_idea import LabeledIdea
from schemas.profile import StudentProfile
from schemas.verdict import GateResult, Sensitivity, Verdict, Versions


def _profile() -> StudentProfile:
    return StudentProfile(
        user_id="u_eval",
        skills=["python"],
        hours_per_week=15,
        weeks_available=12,
        team_size=2,
        compute="laptop",
        goal="portfolio",
        interests=["devtools"],
    )


def _labeled(idx: int, human_v: str, human_score: float | None = 75.0) -> LabeledIdea:
    return LabeledIdea(
        id=f"lbl_{idx}",
        idea_text=f"Idea {idx}",
        profile=_profile(),
        human_verdict=human_v,  # type: ignore[arg-type]
        human_score=human_score,
        labeler="A",
        category="clear_go",
    )


def _verdict(idea_id: str, label: str, score: float) -> Verdict:
    return Verdict(
        idea_id=idea_id,
        version=1,
        run_id="r",
        verdict=label,  # type: ignore[arg-type]
        stability="STABLE",
        score=score,
        confidence=0.9,
        gates=GateResult(evidence="pass", feasibility="pass", risk="pass", duplicate="pass"),
        weights={"demand_pain": 15, "competition": 15, "differentiation": 15, "feasibility": 25, "risk": 10, "learning": 20},
        thresholds={"T_go": 70.0, "T_no": 50.0, "floor": 1.5},
        scores=[],
        weakest_dimension=None,
        what_would_make_go=[],
        sensitivity=Sensitivity(runs=14, flipped=0),
        versions=Versions(engine="m11@v1", rubrics="r5", profile_weights="w2"),
    )


def _all_pass() -> dict[str, str]:
    return {
        "invalid_json": "pass",
        "tool_timeout": "pass",
        "empty_source": "pass",
        "poisoned_page": "pass",
    }


def test_confusion_matrix_correct() -> None:
    items = [_labeled(1, "GO", 80.0), _labeled(2, "PIVOT", 60.0)]
    preds = {"lbl_1": _verdict("lbl_1", "GO", 80.0), "lbl_2": _verdict("lbl_2", "NO-GO", 40.0)}
    rep = run_evaluation(items, {"agreement": 0.0}, predictor=lambda i: preds[i.id], behaviour_runner=_all_pass)
    assert rep["confusion_matrix"] == {"GO": {"GO": 1}, "PIVOT": {"NO-GO": 1}}


def test_agreement_computed_correctly() -> None:
    items = [_labeled(1, "GO"), _labeled(2, "PIVOT"), _labeled(3, "NO-GO"), _labeled(4, "GO")]
    preds = {
        "lbl_1": _verdict("lbl_1", "GO", 80.0),
        "lbl_2": _verdict("lbl_2", "PIVOT", 60.0),
        "lbl_3": _verdict("lbl_3", "NO-GO", 30.0),
        "lbl_4": _verdict("lbl_4", "PIVOT", 65.0),
    }
    rep = run_evaluation(items, {"agreement": 0.0}, predictor=lambda i: preds[i.id], behaviour_runner=_all_pass)
    assert rep["agreement"] == pytest.approx(0.75)


def test_mae_computed_correctly() -> None:
    items = [_labeled(1, "GO", 80.0), _labeled(2, "PIVOT", 60.0)]
    preds = {"lbl_1": _verdict("lbl_1", "GO", 75.0), "lbl_2": _verdict("lbl_2", "PIVOT", 65.0)}
    rep = run_evaluation(items, {"agreement": 0.0}, predictor=lambda i: preds[i.id], behaviour_runner=_all_pass)
    assert rep["mean_absolute_error"] == pytest.approx(5.0)


def test_regression_detected_when_agreement_drops() -> None:
    items = [_labeled(1, "GO"), _labeled(2, "GO")]
    preds = {"lbl_1": _verdict("lbl_1", "PIVOT", 60.0), "lbl_2": _verdict("lbl_2", "PIVOT", 60.0)}
    rep = run_evaluation(items, {"agreement": 0.80}, predictor=lambda i: preds[i.id], behaviour_runner=_all_pass)
    assert rep["baseline_diff"]["regression"] is True
    assert any("agreement dropped" in r for r in rep["baseline_diff"]["regression_reasons"])


def test_no_regression_when_stable() -> None:
    items = [_labeled(1, "GO", 80.0)]
    preds = {"lbl_1": _verdict("lbl_1", "GO", 80.0)}
    rep = run_evaluation(items, {"agreement": 0.90, "mean_absolute_error": 1.0}, predictor=lambda i: preds[i.id], behaviour_runner=_all_pass)
    assert rep["baseline_diff"]["regression"] is False


def test_behaviour_tests_all_pass_when_system_healthy() -> None:
    items = [_labeled(1, "GO", 80.0)]
    preds = {"lbl_1": _verdict("lbl_1", "GO", 80.0)}
    rep = run_evaluation(items, {"agreement": 0.0}, predictor=lambda i: preds[i.id])
    assert rep["behaviour_tests"] == {
        "invalid_json": "pass",
        "tool_timeout": "pass",
        "empty_source": "pass",
        "poisoned_page": "pass",
    }


def test_exit_code_1_on_regression(tmp_path: Path) -> None:
    label_path = tmp_path / "labels.json"
    out_path = tmp_path / "out.json"
    base_path = tmp_path / "base.json"
    # lbl_005 has thin_evidence -> matches; set baseline agreement=1.0 while forcing mismatch via clear_go with low scores
    item = _labeled(1, "GO", 80.0)
    item.human_dimension_scores = {
        "demand_pain": 1.0,
        "competition": 1.0,
        "differentiation": 1.0,
        "feasibility": 1.0,
        "risk": 1.0,
        "learning": 1.0,
    }
    label_path.write_text(json.dumps([item.model_dump(mode="json")]), encoding="utf-8")
    base_path.write_text(json.dumps({"agreement": 0.95}), encoding="utf-8")

    code = main(
        [
            "--label-set",
            str(label_path),
            "--out",
            str(out_path),
            "--baseline",
            str(base_path),
            "--fail-on-regression",
        ]
    )
    assert code == 1


def test_exit_code_0_on_pass(tmp_path: Path) -> None:
    out_path = tmp_path / "out.json"
    code = main(
        [
            "--label-set",
            str(_REPO_ROOT / "fixtures" / "labeled_set_example.json"),
            "--out",
            str(out_path),
            "--baseline",
            str(_REPO_ROOT / "config" / "eval_baseline.json"),
            "--fail-on-regression",
        ]
    )
    assert code == 0
    assert out_path.is_file()
