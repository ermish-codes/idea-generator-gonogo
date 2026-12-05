"""Unit tests for verdict threshold tuning and config application."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from jobs.tuning import apply_tuning as apply_mod
from jobs.tuning import tune_verdict as tune_mod


def _make_fake_labelled_set(path: Path) -> Path:
    items = [
        {
            "id": "fake_1",
            "idea_text": "Idea 1",
            "profile": {
                "user_id": "u1",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 10,
                "team_size": 1,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["devtools"],
            },
            "human_verdict": "GO",
            "human_score": 80.0,
            "human_dimension_scores": {
                "demand_pain": 4.0,
                "competition": 4.0,
                "differentiation": 4.0,
                "feasibility": 4.0,
                "risk": 4.0,
                "learning": 4.0,
            },
            "labeler": "A",
            "notes": None,
            "category": "clear_go",
        },
        {
            "id": "fake_2",
            "idea_text": "Idea 2",
            "profile": {
                "user_id": "u2",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 10,
                "team_size": 1,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["devtools"],
            },
            "human_verdict": "NO-GO",
            "human_score": 30.0,
            "human_dimension_scores": {
                "demand_pain": 1.5,
                "competition": 1.5,
                "differentiation": 1.5,
                "feasibility": 2.0,
                "risk": 2.0,
                "learning": 2.0,
            },
            "labeler": "A",
            "notes": None,
            "category": "clear_no_go",
        },
        {
            "id": "fake_3",
            "idea_text": "Idea 3",
            "profile": {
                "user_id": "u3",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 10,
                "team_size": 1,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["devtools"],
            },
            "human_verdict": "GO",
            "human_score": 72.0,
            "human_dimension_scores": {
                "demand_pain": 3.6,
                "competition": 3.5,
                "differentiation": 3.6,
                "feasibility": 3.7,
                "risk": 3.6,
                "learning": 3.5,
            },
            "labeler": "A",
            "notes": None,
            "category": "borderline",
        },
        {
            "id": "fake_4",
            "idea_text": "Idea 4",
            "profile": {
                "user_id": "u4",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 10,
                "team_size": 1,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["devtools"],
            },
            "human_verdict": "PIVOT",
            "human_score": 55.0,
            "human_dimension_scores": {
                "demand_pain": 2.8,
                "competition": 2.8,
                "differentiation": 2.8,
                "feasibility": 2.8,
                "risk": 2.8,
                "learning": 2.8,
            },
            "labeler": "B",
            "notes": None,
            "category": "borderline",
        },
        {
            "id": "fake_5",
            "idea_text": "Idea 5",
            "profile": {
                "user_id": "u5",
                "skills": ["python"],
                "hours_per_week": 10,
                "weeks_available": 10,
                "team_size": 1,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["devtools"],
            },
            "human_verdict": "INSUFFICIENT_EVIDENCE",
            "human_score": None,
            "human_dimension_scores": {
                "demand_pain": 3.0,
                "competition": 3.0,
                "differentiation": 3.0,
                "feasibility": 3.0,
                "risk": 3.0,
                "learning": 3.0,
            },
            "labeler": "B",
            "notes": None,
            "category": "thin_evidence",
        },
    ]
    path.write_text(json.dumps(items), encoding="utf-8")
    return path


def _mock_verdict_factory(mapping_by_t_go: dict[float, dict[str, str]]) -> Any:
    def _fake_compute_verdict(
        *,
        idea_id: str,
        config: Any,
        **_: Any,
    ) -> SimpleNamespace:
        per_idea = mapping_by_t_go.get(float(config.T_go), {})
        return SimpleNamespace(verdict=per_idea.get(idea_id, "PIVOT"))

    return _fake_compute_verdict


def test_confusion_matrix_shape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    labelled = _make_fake_labelled_set(tmp_path / "labelled.json")
    monkeypatch.setattr(
        tune_mod,
        "compute_verdict",
        _mock_verdict_factory(
            {
                70.0: {
                    "fake_1": "GO",
                    "fake_2": "NO-GO",
                    "fake_3": "GO",
                    "fake_4": "PIVOT",
                    "fake_5": "INSUFFICIENT_EVIDENCE",
                }
            }
        ),
    )

    report = tune_mod.tune(
        labelled_set_path=str(labelled),
        out_dir=str(tmp_path / "out"),
        presets=["portfolio"],
        T_go_grid=[70.0],
        T_no_grid=[50.0],
        floor_grid=[1.5],
    )
    cm = report["best"]["confusion_matrix"]
    expected_labels = {"GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"}
    assert set(cm.keys()) == expected_labels
    for row in cm.values():
        assert set(row.keys()) == expected_labels


def test_agreement_calculated_correctly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    labelled = _make_fake_labelled_set(tmp_path / "labelled.json")
    # 3 matches (fake_1=GO, fake_2=NO-GO, fake_4=PIVOT), 2 mismatches -> 3/5 = 0.6
    monkeypatch.setattr(
        tune_mod,
        "compute_verdict",
        _mock_verdict_factory(
            {
                70.0: {
                    "fake_1": "GO",
                    "fake_2": "NO-GO",
                    "fake_3": "PIVOT",  # human GO
                    "fake_4": "PIVOT",
                    "fake_5": "PIVOT",  # human INSUFFICIENT_EVIDENCE
                }
            }
        ),
    )

    report = tune_mod.tune(
        labelled_set_path=str(labelled),
        out_dir=str(tmp_path / "out"),
        presets=["portfolio"],
        T_go_grid=[70.0],
        T_no_grid=[50.0],
        floor_grid=[1.5],
    )
    assert report["best"]["agreement"] == 0.6


def test_false_positive_go_counted_separately(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    labelled = _make_fake_labelled_set(tmp_path / "labelled.json")
    # fake_2 has human=NO-GO, system=GO -> 1 false_positive_go
    monkeypatch.setattr(
        tune_mod,
        "compute_verdict",
        _mock_verdict_factory(
            {
                70.0: {
                    "fake_1": "GO",
                    "fake_2": "GO",
                    "fake_3": "GO",
                    "fake_4": "PIVOT",
                    "fake_5": "INSUFFICIENT_EVIDENCE",
                }
            }
        ),
    )

    report = tune_mod.tune(
        labelled_set_path=str(labelled),
        out_dir=str(tmp_path / "out"),
        presets=["portfolio"],
        T_go_grid=[70.0],
        T_no_grid=[50.0],
        floor_grid=[1.5],
    )
    assert report["best"]["false_positive_go"] == 1
    assert report["best"]["wrong_go_ids"] == ["fake_2"]


def test_false_negative_go_counted_separately(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    labelled = _make_fake_labelled_set(tmp_path / "labelled.json")
    # fake_1 and fake_3 have human=GO; fake_3 predicted NO-GO -> 1 false_negative_go
    monkeypatch.setattr(
        tune_mod,
        "compute_verdict",
        _mock_verdict_factory(
            {
                70.0: {
                    "fake_1": "GO",
                    "fake_2": "NO-GO",
                    "fake_3": "NO-GO",
                    "fake_4": "PIVOT",
                    "fake_5": "INSUFFICIENT_EVIDENCE",
                }
            }
        ),
    )

    report = tune_mod.tune(
        labelled_set_path=str(labelled),
        out_dir=str(tmp_path / "out"),
        presets=["portfolio"],
        T_go_grid=[70.0],
        T_no_grid=[50.0],
        floor_grid=[1.5],
    )
    assert report["best"]["false_negative_go"] == 1
    assert report["best"]["missed_go_ids"] == ["fake_3"]


def test_grid_search_returns_sorted_by_agreement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    labelled = _make_fake_labelled_set(tmp_path / "labelled.json")
    monkeypatch.setattr(
        tune_mod,
        "compute_verdict",
        _mock_verdict_factory(
            {
                65.0: {
                    "fake_1": "GO",
                    "fake_2": "NO-GO",
                    "fake_3": "GO",
                    "fake_4": "PIVOT",
                    "fake_5": "INSUFFICIENT_EVIDENCE",
                },
                70.0: {
                    "fake_1": "GO",
                    "fake_2": "NO-GO",
                    "fake_3": "PIVOT",
                    "fake_4": "PIVOT",
                    "fake_5": "PIVOT",
                },
                75.0: {
                    "fake_1": "PIVOT",
                    "fake_2": "PIVOT",
                    "fake_3": "PIVOT",
                    "fake_4": "PIVOT",
                    "fake_5": "PIVOT",
                },
            }
        ),
    )

    report = tune_mod.tune(
        labelled_set_path=str(labelled),
        out_dir=str(tmp_path / "out"),
        presets=["portfolio"],
        T_go_grid=[75.0, 70.0, 65.0],
        T_no_grid=[50.0],
        floor_grid=[1.5],
    )
    agreements = [r["agreement"] for r in report["grid_results"]]
    assert agreements == sorted(agreements, reverse=True)
    assert report["best"]["T_go"] == 65.0
    assert report["best"]["agreement"] == 1.0


def test_tiebreak_by_false_positive_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    labelled = _make_fake_labelled_set(tmp_path / "labelled.json")
    # Both T_go=65 and T_go=70 achieve 4/5 = 0.8 agreement,
    # but T_go=65 has false_positive_go=1 (fake_2->GO) while T_go=70 has false_positive_go=0.
    monkeypatch.setattr(
        tune_mod,
        "compute_verdict",
        _mock_verdict_factory(
            {
                65.0: {
                    "fake_1": "GO",
                    "fake_2": "GO",  # FP GO!
                    "fake_3": "GO",
                    "fake_4": "PIVOT",
                    "fake_5": "INSUFFICIENT_EVIDENCE",
                },
                70.0: {
                    "fake_1": "GO",
                    "fake_2": "NO-GO",
                    "fake_3": "PIVOT",  # not GO, but not FP GO
                    "fake_4": "PIVOT",
                    "fake_5": "INSUFFICIENT_EVIDENCE",
                },
            }
        ),
    )

    report = tune_mod.tune(
        labelled_set_path=str(labelled),
        out_dir=str(tmp_path / "out"),
        presets=["portfolio"],
        T_go_grid=[65.0, 70.0],
        T_no_grid=[50.0],
        floor_grid=[1.5],
    )
    assert report["best"]["T_go"] == 70.0
    assert report["best"]["false_positive_go"] == 0


def _write_sample_yaml_and_best_config(tmp_path: Path) -> tuple[Path, Path, dict[str, Any]]:
    weights = {
        "startup": {
            "demand_pain": 25,
            "competition": 20,
            "differentiation": 20,
            "feasibility": 15,
            "risk": 15,
            "learning": 5,
        },
        "portfolio": {
            "demand_pain": 15,
            "competition": 15,
            "differentiation": 15,
            "feasibility": 25,
            "risk": 10,
            "learning": 20,
        },
        "course_project": {
            "demand_pain": 10,
            "competition": 10,
            "differentiation": 15,
            "feasibility": 35,
            "risk": 10,
            "learning": 20,
        },
    }
    cfg_path = tmp_path / "verdict_config.yaml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "engine_version": "m11@v1",
                "rubric_version": "r5",
                "profile_weights_version": "w2",
                "thresholds": {"T_go": 70, "T_no": 50, "floor": 1.5},
                "weights": weights,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    best_path = tmp_path / "best_config.json"
    best_path.write_text(
        json.dumps(
            {
                "best": {"T_go": 65, "T_no": 45, "floor": 1.0},
                "recommendation": {
                    "action": "update_config",
                    "config_changes": {
                        "thresholds.T_go": 65,
                        "thresholds.T_no": 45,
                        "thresholds.floor": 1.0,
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    return best_path, cfg_path, weights


def test_apply_tuning_updates_yaml(tmp_path: Path) -> None:
    best_path, cfg_path, _ = _write_sample_yaml_and_best_config(tmp_path)
    diff = apply_mod.apply_tuning(best_config_path=best_path, config_path=cfg_path)
    updated = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    assert updated["thresholds"] == {"T_go": 65, "T_no": 45, "floor": 1.0}
    assert "T_go: 65" in diff


def test_apply_tuning_bumps_version(tmp_path: Path) -> None:
    best_path, cfg_path, _ = _write_sample_yaml_and_best_config(tmp_path)
    apply_mod.apply_tuning(best_config_path=best_path, config_path=cfg_path)
    updated = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    assert updated["profile_weights_version"] == "w3"


def test_apply_tuning_never_touches_weights(tmp_path: Path) -> None:
    best_path, cfg_path, original_weights = _write_sample_yaml_and_best_config(tmp_path)
    apply_mod.apply_tuning(best_config_path=best_path, config_path=cfg_path)
    updated = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    assert updated["weights"] == original_weights
