"""Comprehensive tests for the deterministic Verdict Engine (M11) and FastAPI app."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.dimension_score import DimensionScore
from schemas.profile import StudentProfile
from services.verdict.src.main import app
from services.verdict.src.verdict_engine import (
    DEFAULT_THRESHOLDS,
    DIMENSIONS,
    WEIGHT_PRESETS,
    EngineConfig,
    GateInputs,
    apply_challenge_penalties,
    apply_whatif,
    compute_confidence,
    compute_verdict,
    decide_verdict,
    default_config_for_goal,
    evaluate_gates,
    run_sensitivity,
    weighted_score,
    what_would_make_go,
)

client = TestClient(app)


def _make_profile(goal: str = "portfolio") -> StudentProfile:
    return StudentProfile(
        user_id="stu_1",
        skills=["python", "fastapi"],
        hours_per_week=15,
        weeks_available=12,
        team_size=2,
        compute="laptop",
        goal=goal,  # type: ignore[arg-type]
        interests=["devtools", "edtech"],
    )


def _make_dim_scores(
    scores_map: dict[str, float] | None = None,
    confs_map: dict[str, float] | None = None,
) -> list[DimensionScore]:
    default_scores = {
        "demand_pain": 3.5,
        "competition": 2.0,
        "differentiation": 3.0,
        "feasibility": 4.0,
        "risk": 3.5,
        "learning": 4.5,
    }
    s_map = scores_map or default_scores
    c_map = confs_map or {d: 0.8 for d in DIMENSIONS}
    return [
        DimensionScore(
            dimension=d,  # type: ignore[arg-type]
            score=s_map[d],
            confidence=c_map[d],
            evidence_ids=[f"ev_{d}_1"],
            reason=f"Evaluated {d}",
            rubric_version="r5",
            model="deterministic-test",
        )
        for d in DIMENSIONS
    ]


def _passing_gates(diff_score: float = 3.0) -> GateInputs:
    return GateInputs(
        n_independent_sources=4,
        n_platforms=2,
        estimated_effort_hours=150.0,
        available_hours=360.0,
        has_legal_or_safety_blocker=False,
        blocker_name=None,
        has_same_user_clone=False,
        clone_product_name=None,
        differentiation_score=diff_score,
    )


def test_portfolio_worked_example_exact() -> None:
    profile = _make_profile("portfolio")
    dim_scores = _make_dim_scores()
    gates = _passing_gates(diff_score=3.0)
    cfg = default_config_for_goal("portfolio")

    verdict = compute_verdict("idea_1", 1, "run_1", profile, dim_scores, gates, cfg)

    assert verdict.verdict == "GO"
    assert verdict.score == pytest.approx(70.5, rel=1e-3)
    assert verdict.confidence == pytest.approx(0.7 * 0.8 + 0.3 * (4 / 5), rel=1e-3)
    assert verdict.stability == "BORDERLINE"
    assert verdict.weakest_dimension is None

    # Apply feasibility weight 25 -> 20 with proportional redistribution
    other_sum = 75.0
    redist_weights = {
        d: (20.0 if d == "feasibility" else w + 5.0 * (w / other_sum))
        for d, w in cfg.weights.items()
    }
    assert sum(redist_weights.values()) == pytest.approx(100.0, rel=1e-6)
    shifted_score = weighted_score({d.dimension: d.score for d in dim_scores}, redist_weights)
    assert shifted_score == pytest.approx(69.87, rel=1e-2)

    shifted_cfg = EngineConfig(
        weights=redist_weights,
        T_go=cfg.T_go,
        T_no=cfg.T_no,
        floor=cfg.floor,
        profile_weights_version=cfg.profile_weights_version,
        rubric_version=cfg.rubric_version,
        engine_version=cfg.engine_version,
    )
    shifted_verdict, weakest, _, _ = decide_verdict(
        shifted_score,
        {d.dimension: d.score for d in dim_scores},
        verdict.confidence,
        shifted_cfg,
    )
    assert shifted_verdict == "PIVOT"
    assert weakest == "competition"


def test_whatif_competition_2_to_3() -> None:
    profile = _make_profile("portfolio")
    dim_scores = _make_dim_scores()
    gates = _passing_gates(diff_score=3.0)
    cfg = default_config_for_goal("portfolio")

    orig = compute_verdict("idea_1", 1, "run_1", profile, dim_scores, gates, cfg)
    updated = apply_whatif(
        orig,
        {"dimension": "competition", "new_score": 3.0},
        profile,
        dim_scores,
        gates,
        cfg,
    )

    assert updated.version == 2
    assert updated.score == pytest.approx(73.5, rel=1e-3)
    assert updated.verdict == "GO"
    assert updated.stability == "STABLE"


def test_gate_evidence_fails() -> None:
    gates = GateInputs(
        n_independent_sources=2,
        n_platforms=2,
        estimated_effort_hours=100.0,
        available_hours=200.0,
        has_legal_or_safety_blocker=False,
        blocker_name=None,
        has_same_user_clone=False,
        clone_product_name=None,
        differentiation_score=3.5,
    )
    res, forced, reason = evaluate_gates(gates)
    assert forced == "INSUFFICIENT_EVIDENCE"
    assert reason is not None and "2 sources on 2 platforms" in reason
    assert res.evidence == "fail"
    assert res.feasibility == "pass"
    assert res.risk == "pass"
    assert res.duplicate == "pass"


def test_gate_evidence_exactly_3_sources_2_platforms() -> None:
    gates = _passing_gates()
    gates.n_independent_sources = 3
    gates.n_platforms = 2
    res, forced, reason = evaluate_gates(gates)
    assert res.evidence == "pass"
    assert forced is None
    assert reason is None


def test_gate_evidence_5_sources_1_platform() -> None:
    gates = _passing_gates()
    gates.n_independent_sources = 5
    gates.n_platforms = 1
    res, forced, _ = evaluate_gates(gates)
    assert res.evidence == "fail"
    assert forced == "INSUFFICIENT_EVIDENCE"


def test_gate_feasibility_fails() -> None:
    gates = _passing_gates()
    gates.available_hours = 100.0
    gates.estimated_effort_hours = 200.0
    res, forced, reason = evaluate_gates(gates)
    assert res.feasibility == "fail"
    assert forced == "NO-GO"
    assert reason is not None and "hours gap" in reason


def test_gate_feasibility_exact_edge() -> None:
    gates = _passing_gates()
    gates.available_hours = 200.0
    gates.estimated_effort_hours = 200.0
    res, forced, _ = evaluate_gates(gates)
    assert res.feasibility == "pass"
    assert forced is None


def test_gate_risk_fails() -> None:
    gates = _passing_gates()
    gates.has_legal_or_safety_blocker = True
    gates.blocker_name = "FERPA violation"
    res, forced, reason = evaluate_gates(gates)
    assert res.risk == "fail"
    assert forced == "NO-GO"
    assert reason is not None and "FERPA violation" in reason


def test_gate_duplicate_fails_when_diff_low() -> None:
    gates = _passing_gates(diff_score=2.0)
    gates.has_same_user_clone = True
    gates.clone_product_name = "Notion"
    res, forced, reason = evaluate_gates(gates)
    assert res.duplicate == "fail"
    assert forced == "NO-GO"
    assert reason is not None and "Notion" in reason


def test_gate_duplicate_passes_when_diff_high() -> None:
    gates = _passing_gates(diff_score=3.0)
    gates.has_same_user_clone = True
    gates.clone_product_name = "Notion"
    res, forced, _ = evaluate_gates(gates)
    assert res.duplicate == "pass"
    assert forced is None


def test_gate_duplicate_passes_when_no_clone() -> None:
    gates = _passing_gates(diff_score=1.0)
    gates.has_same_user_clone = False
    res, forced, _ = evaluate_gates(gates)
    assert res.duplicate == "pass"
    assert forced is None


def test_gates_priority_order() -> None:
    gates = GateInputs(
        n_independent_sources=1,
        n_platforms=1,
        estimated_effort_hours=500.0,
        available_hours=10.0,
        has_legal_or_safety_blocker=True,
        blocker_name="GDPR",
        has_same_user_clone=True,
        clone_product_name="CloneX",
        differentiation_score=1.0,
    )
    res, forced, reason = evaluate_gates(gates)
    assert res.evidence == "fail"
    assert res.feasibility == "fail"
    assert res.risk == "fail"
    assert res.duplicate == "fail"
    assert forced == "INSUFFICIENT_EVIDENCE"
    assert reason is not None and "evidence gate" in reason


def test_confidence_below_half_forces_insufficient() -> None:
    profile = _make_profile("portfolio")
    dim_scores = _make_dim_scores(confs_map={d: 0.3 for d in DIMENSIONS})
    gates = _passing_gates()
    gates.n_independent_sources = 3  # 0.7*0.3 + 0.3*0.6 = 0.21 + 0.18 = 0.39 < 0.5
    cfg = default_config_for_goal("portfolio")

    verdict = compute_verdict("idea_c", 1, "run_c", profile, dim_scores, gates, cfg)
    assert verdict.confidence < 0.5
    assert verdict.verdict == "INSUFFICIENT_EVIDENCE"
    assert verdict.stability == "STABLE"


def test_confidence_formula_exact() -> None:
    confs = {
        "demand_pain": 0.9,
        "competition": 0.6,
        "differentiation": 0.8,
        "feasibility": 0.7,
        "risk": 0.8,
        "learning": 1.0,
    }
    dim_scores = _make_dim_scores(confs_map=confs)
    # mean = 4.8 / 6 = 0.8; n_sources=4 -> min(1, 0.8)=0.8 -> 0.7*0.8 + 0.3*0.8 = 0.8
    assert compute_confidence(dim_scores, 4) == pytest.approx(0.8, rel=1e-3)
    # n_sources=10 -> capped at 1.0 -> 0.7*0.8 + 0.3*1.0 = 0.86
    assert compute_confidence(dim_scores, 10) == pytest.approx(0.86, rel=1e-3)


def test_floor_breach_forces_pivot() -> None:
    scores = {
        "demand_pain": 4.8,
        "competition": 4.5,
        "differentiation": 4.5,
        "feasibility": 4.8,
        "risk": 1.0,
        "learning": 4.5,
    }
    cfg = default_config_for_goal("portfolio")
    overall = weighted_score(scores, cfg.weights)
    assert overall >= cfg.T_go
    verdict, weakest, _, _ = decide_verdict(overall, scores, 0.9, cfg)
    assert verdict == "PIVOT"
    assert weakest == "risk"


def test_below_T_no_forces_no_go() -> None:
    scores = {d: 2.0 for d in DIMENSIONS}
    cfg = default_config_for_goal("portfolio")
    overall = weighted_score(scores, cfg.weights)
    assert overall == pytest.approx(40.0, rel=1e-3)
    verdict, weakest, _, _ = decide_verdict(overall, scores, 0.9, cfg)
    assert verdict == "NO-GO"
    assert weakest is None


def test_between_T_no_and_T_go_gives_pivot() -> None:
    scores = {
        "demand_pain": 3.0,
        "competition": 2.5,
        "differentiation": 3.0,
        "feasibility": 3.0,
        "risk": 3.0,
        "learning": 3.5,
    }
    cfg = default_config_for_goal("portfolio")
    overall = weighted_score(scores, cfg.weights)
    assert 50.0 <= overall < 70.0
    verdict, weakest, _, _ = decide_verdict(overall, scores, 0.9, cfg)
    assert verdict == "PIVOT"
    assert weakest == "competition"


def test_go_when_stable() -> None:
    scores = {d: 4.5 for d in DIMENSIONS}
    cfg = default_config_for_goal("startup")
    overall = weighted_score(scores, cfg.weights)
    verdict, weakest, stability, sens = decide_verdict(overall, scores, 0.9, cfg)
    assert verdict == "GO"
    assert weakest is None
    assert stability == "STABLE"
    assert sens["flipped"] == 0


def test_go_when_borderline() -> None:
    scores = {
        "demand_pain": 3.5,
        "competition": 2.0,
        "differentiation": 3.0,
        "feasibility": 4.0,
        "risk": 3.5,
        "learning": 4.5,
    }
    cfg = default_config_for_goal("portfolio")
    overall = weighted_score(scores, cfg.weights)
    verdict, _, stability, sens = decide_verdict(overall, scores, 0.85, cfg)
    assert verdict == "GO"
    assert stability == "BORDERLINE"
    assert sens["flipped"] > 0


def test_sensitivity_redistribution_keeps_sum_100() -> None:
    cfg = default_config_for_goal("startup")
    for dim in DIMENSIONS:
        w_dim = cfg.weights[dim]
        other_dims = [d for d in DIMENSIONS if d != dim]
        other_sum = sum(cfg.weights[d] for d in other_dims)
        delta_w = w_dim * 0.2
        for sign in (-1.0, 1.0):
            pw = dict(cfg.weights)
            pw[dim] = w_dim + sign * delta_w
            for other in other_dims:
                pw[other] = cfg.weights[other] - sign * delta_w * (cfg.weights[other] / other_sum)
            assert sum(pw.values()) == pytest.approx(100.0, rel=1e-9)

    # Also invoke run_sensitivity directly to confirm return structure
    scores = {d: 3.5 for d in DIMENSIONS}
    confs = {d: 0.8 for d in DIMENSIONS}
    stability, flipped, flips = run_sensitivity(scores, confs, cfg)
    assert stability in ("STABLE", "BORDERLINE")
    assert flipped == len(flips)


def test_challenge_penalty_capped() -> None:
    scores = {d: 4.0 for d in DIMENSIONS}
    confs = {d: 0.9 for d in DIMENSIONS}
    objections = [
        {"dimension": "demand_pain", "accepted": True, "backed_by_evidence": True}
        for _ in range(5)
    ]
    new_scores, new_confs = apply_challenge_penalties(scores, confs, objections)
    assert new_scores["demand_pain"] == pytest.approx(3.0, rel=1e-3)
    assert new_confs["demand_pain"] == pytest.approx(0.4, rel=1e-3)


def test_challenge_penalty_requires_evidence() -> None:
    scores = {d: 4.0 for d in DIMENSIONS}
    confs = {d: 0.9 for d in DIMENSIONS}
    objections = [
        {"dimension": "risk", "accepted": True, "backed_by_evidence": False},
        {"dimension": "risk", "accepted": False, "backed_by_evidence": True},
        {"dimension": "unknown_dim", "accepted": True, "backed_by_evidence": True},
    ]
    new_scores, new_confs = apply_challenge_penalties(scores, confs, objections)
    assert new_scores["risk"] == pytest.approx(4.0, rel=1e-3)
    assert new_confs["risk"] == pytest.approx(0.9, rel=1e-3)


def test_determinism() -> None:
    profile = _make_profile("course_project")
    dim_scores = _make_dim_scores()
    gates = _passing_gates()
    cfg = default_config_for_goal("course_project")

    v1 = compute_verdict("idea_det", 1, "run_det", profile, dim_scores, gates, cfg)
    v2 = compute_verdict("idea_det", 1, "run_det", profile, dim_scores, gates, cfg)
    assert v1.model_dump() == v2.model_dump()


def test_all_six_dimensions_present_in_output() -> None:
    profile = _make_profile("portfolio")
    dim_scores = _make_dim_scores()
    gates = _passing_gates()
    cfg = default_config_for_goal("portfolio")

    verdict = compute_verdict("idea_6", 1, "run_6", profile, dim_scores, gates, cfg)
    dims = [s.dimension for s in verdict.scores]
    assert len(dims) == 6
    assert set(dims) == set(DIMENSIONS)


def test_weight_presets_sum_to_100() -> None:
    for preset_name, weights in WEIGHT_PRESETS.items():
        assert sum(weights.values()) == pytest.approx(100.0, rel=1e-6), preset_name


def test_config_yaml_loads() -> None:
    cfg_path = _REPO_ROOT / "config" / "verdict_config.yaml"
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    assert DEFAULT_THRESHOLDS["T_go"] == pytest.approx(float(data["thresholds"]["T_go"]))
    assert DEFAULT_THRESHOLDS["T_no"] == pytest.approx(float(data["thresholds"]["T_no"]))
    assert DEFAULT_THRESHOLDS["floor"] == pytest.approx(float(data["thresholds"]["floor"]))
    for preset, weights in data["weights"].items():
        for dim, val in weights.items():
            assert WEIGHT_PRESETS[preset][dim] == pytest.approx(float(val))


def test_validation_rejects_missing_dimension() -> None:
    profile = _make_profile("portfolio")
    dim_scores = _make_dim_scores()[:-1]  # 5 dims
    payload = {
        "idea_id": "idea_bad",
        "version": 1,
        "run_id": "run_bad",
        "profile": profile.model_dump(),
        "dimension_scores": [s.model_dump() for s in dim_scores],
        "gates": {
            "n_independent_sources": 4,
            "n_platforms": 2,
            "estimated_effort_hours": 100,
            "available_hours": 200,
            "has_legal_or_safety_blocker": False,
            "blocker_name": None,
            "has_same_user_clone": False,
            "clone_product_name": None,
            "differentiation_score": 3.0,
        },
    }
    resp = client.post("/verdict", json=payload)
    assert resp.status_code == 422


def test_validation_rejects_duplicate_dimension() -> None:
    profile = _make_profile("portfolio")
    dim_scores = _make_dim_scores()
    dim_scores.append(dim_scores[0].model_copy())  # 7 dims with duplicate
    payload = {
        "idea_id": "idea_dup",
        "version": 1,
        "run_id": "run_dup",
        "profile": profile.model_dump(),
        "dimension_scores": [s.model_dump() for s in dim_scores],
        "gates": {
            "n_independent_sources": 4,
            "n_platforms": 2,
            "estimated_effort_hours": 100,
            "available_hours": 200,
            "has_legal_or_safety_blocker": False,
            "blocker_name": None,
            "has_same_user_clone": False,
            "clone_product_name": None,
            "differentiation_score": 3.0,
        },
    }
    resp = client.post("/verdict", json=payload)
    assert resp.status_code == 422


def test_what_would_make_go_empty_when_no_stable_go_possible() -> None:
    profile = _make_profile("portfolio")
    scores = {
        "demand_pain": 3.5,
        "competition": 2.0,
        "differentiation": 2.0,
        "feasibility": 3.5,
        "risk": 3.5,
        "learning": 4.0,
    }
    dim_scores = _make_dim_scores(scores_map=scores)
    gates = _passing_gates(diff_score=2.0)
    cfg = default_config_for_goal("portfolio")
    verdict = compute_verdict("idea_api", 1, "run_api", profile, dim_scores, gates, cfg)
    assert verdict.verdict == "PIVOT"
    assert verdict.score == 63.0
    assert verdict.what_would_make_go == []


def test_what_would_make_go_worked_example() -> None:
    """Spec worked example: comp 2.0 -> 3.0 gives 73.5 stable GO."""
    profile = _make_profile("portfolio")
    scores = {
        "demand_pain": 3.5,
        "competition": 2.0,
        "differentiation": 3.0,
        "feasibility": 4.0,
        "risk": 3.5,
        "learning": 4.5,
    }
    dim_scores = _make_dim_scores(scores_map=scores)
    gates = _passing_gates(diff_score=3.0)
    cfg = default_config_for_goal("portfolio")
    verdict = compute_verdict("idea_we", 1, "run_we", profile, dim_scores, gates, cfg)
    assert verdict.verdict == "GO"
    assert abs(verdict.score - 70.5) < 0.01
    assert verdict.stability == "BORDERLINE"

    change = {"dimension": "competition", "new_score": 3.0}
    new_verdict = apply_whatif(verdict, change, profile, dim_scores, gates, cfg)
    assert abs(new_verdict.score - 73.5) < 0.01
    assert new_verdict.verdict == "GO"
    assert new_verdict.stability == "STABLE"
    assert new_verdict.version == verdict.version + 1


def test_api_endpoints_work() -> None:
    profile = _make_profile("portfolio")
    scores = {
        "demand_pain": 3.5,
        "competition": 2.0,
        "differentiation": 3.0,
        "feasibility": 4.0,
        "risk": 3.5,
        "learning": 4.5,
    }
    dim_scores = _make_dim_scores(scores_map=scores)
    gates = _passing_gates(diff_score=3.0)

    payload = {
        "idea_id": "idea_5",
        "version": 2,
        "run_id": "run_90",
        "profile": profile.model_dump(mode="json"),
        "dimension_scores": [d.model_dump(mode="json") for d in dim_scores],
        "gates": gates.__dict__,
    }
    r = client.post("/verdict", json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["verdict"] == "GO"
    assert abs(body["score"] - 70.5) < 0.01
    assert body["stability"] == "BORDERLINE"

    whatif_payload = {
        "verdict": body,
        "change": {"dimension": "competition", "new_score": 3.0},
        "profile": profile.model_dump(mode="json"),
        "new_dimension_scores": [d.model_dump(mode="json") for d in dim_scores],
        "gates": gates.__dict__,
    }
    r2 = client.post("/whatif", json=whatif_payload)
    assert r2.status_code == 200, r2.text
    body2 = r2.json()
    assert body2["version"] == 3
    assert abs(body2["score"] - 73.5) < 0.01
    assert body2["verdict"] == "GO"
    assert body2["stability"] == "STABLE"

    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}
    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert "verdict_requests_total" in metrics_resp.text
    assert "verdict_latency_seconds_bucket" in metrics_resp.text


def test_sensitivity_flips_when_weight_up() -> None:
    # Low competition (1.0? no, >= floor 1.5) and high learning: increasing competition weight (+20%) drops score below 70.
    scores = {
        "demand_pain": 3.5,
        "competition": 1.6,
        "differentiation": 3.5,
        "feasibility": 4.0,
        "risk": 3.5,
        "learning": 4.4,
    }
    cfg = default_config_for_goal("portfolio")
    base = weighted_score(scores, cfg.weights)
    assert base >= cfg.T_go
    confs = {d: 0.9 for d in DIMENSIONS}
    stability, flipped, flips = run_sensitivity(scores, confs, cfg)
    assert stability == "BORDERLINE"
    assert flipped > 0
    assert any(f["perturbation"] == "weight:competition*1.2" for f in flips)


def test_sensitivity_flips_when_weight_down() -> None:
    scores = {
        "demand_pain": 3.5,
        "competition": 2.0,
        "differentiation": 3.0,
        "feasibility": 4.0,
        "risk": 3.5,
        "learning": 4.5,
    }
    cfg = default_config_for_goal("portfolio")
    confs = {d: 0.9 for d in DIMENSIONS}
    stability, flipped, flips = run_sensitivity(scores, confs, cfg)
    assert stability == "BORDERLINE"
    assert flipped > 0
    assert any(f["perturbation"] == "weight:feasibility*0.8" for f in flips)


def test_what_would_make_go_returns_multiple_candidates() -> None:
    profile = _make_profile("portfolio")
    scores = {
        "demand_pain": 3.5,
        "competition": 3.5,
        "differentiation": 3.5,
        "feasibility": 3.2,
        "risk": 3.5,
        "learning": 3.5,
    }
    dim_scores = _make_dim_scores(scores_map=scores)
    gates = _passing_gates(diff_score=3.5)
    cfg = default_config_for_goal("portfolio")

    verdict = compute_verdict("idea_multi", 1, "run_m", profile, dim_scores, gates, cfg)
    assert verdict.verdict == "PIVOT"
    wwmg = what_would_make_go("idea_multi", 1, "run_m", profile, dim_scores, gates, cfg)
    assert len(wwmg) >= 2
    assert all(item.new_verdict == "GO" for item in wwmg)
    # Feasibility has highest weight (25) so needs a smaller delta than lower-weight dims
    assert wwmg[0].change.startswith("raise feasibility")


def test_what_would_make_go_skips_borderline_candidates() -> None:
    profile = _make_profile("portfolio")
    scores = {
        "demand_pain": 3.5,
        "competition": 2.0,
        "differentiation": 3.0,
        "feasibility": 3.8,
        "risk": 3.5,
        "learning": 4.5,
    }
    dim_scores = _make_dim_scores(scores_map=scores)
    gates = _passing_gates(diff_score=3.0)
    cfg = default_config_for_goal("portfolio")

    # Base score = (52.5 + 30 + 45 + 95 + 35 + 90) / 5 = 69.5 (PIVOT).
    # Raising competition to 2.5 (score 71.0) and 3.0 (score 72.5) are both BORDERLINE
    # (demand_pain - 1.0 flips both to PIVOT), so what_would_make_go skips them and
    # returns 3.5 (score 74.0, STABLE GO).
    wwmg = what_would_make_go("idea_skip", 1, "run_s", profile, dim_scores, gates, cfg)
    comp_items = [item for item in wwmg if "competition" in item.change]
    assert len(comp_items) == 1
    assert "to 3.5" in comp_items[0].change


def test_compute_verdict_forced_gate_and_validation_errors() -> None:
    profile = _make_profile("portfolio")
    dim_scores = _make_dim_scores()
    bad_gates = _passing_gates()
    bad_gates.n_independent_sources = 1
    cfg = default_config_for_goal("portfolio")

    forced = compute_verdict("idea_forced", 1, "run_f", profile, dim_scores, bad_gates, cfg)
    assert forced.verdict == "INSUFFICIENT_EVIDENCE"
    assert forced.score == 0.0

    # Wrong count (5 dims)
    with pytest.raises(ValueError, match="Expected exactly 6"):
        compute_verdict("idea_5", 1, "run_5", profile, dim_scores[:-1], _passing_gates(), cfg)

    # Duplicate dimension with count == 6
    dup_scores = dim_scores[:-1] + [dim_scores[0].model_copy()]
    with pytest.raises(ValueError, match="Duplicate dimension"):
        compute_verdict("idea_dup", 1, "run_dup", profile, dup_scores, _passing_gates(), cfg)


def test_additional_coverage_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib
    from types import SimpleNamespace

    import services.verdict.src.main as main_mod
    import services.verdict.src.verdict_engine as ve_mod

    # Cover sys.path insertion in both verdict_engine.py and main.py
    orig_sys_path = list(sys.path)
    try:
        sys.path = [p for p in sys.path if p != str(ve_mod._REPO_ROOT)]
        importlib.reload(ve_mod)
        importlib.reload(main_mod)
    finally:
        sys.path = orig_sys_path

    # Cover _load_config_yaml fallback when file missing or non-dict YAML
    monkeypatch.setattr(Path, "is_file", lambda self: False)
    w_miss, t_miss, v_miss = ve_mod._load_config_yaml()
    assert w_miss["startup"]["demand_pain"] == 25.0
    assert t_miss["T_go"] == 70.0
    assert v_miss["engine_version"] == "m11@v1"

    monkeypatch.setattr(Path, "is_file", lambda self: True)
    monkeypatch.setattr(Path, "read_text", lambda self, encoding="utf-8": "- just a list\n")
    w_bad, _, _ = ve_mod._load_config_yaml()
    assert w_bad["portfolio"]["feasibility"] == 25.0
    monkeypatch.undo()

    # Cover decide_verdict(..., run_sens=False)
    scores = {d: 4.0 for d in DIMENSIONS}
    cfg = default_config_for_goal("portfolio")
    v_label, _, stab, sens = decide_verdict(80.0, scores, 0.9, cfg, run_sens=False)
    assert v_label == "GO"
    assert stab == "STABLE"
    assert sens["runs"] == 0

    # Cover _validate_dim_scores missing dimension branch
    fake_dims = [SimpleNamespace(dimension=d, score=3.0, confidence=0.8) for d in DIMENSIONS[:-1]]
    fake_dims.append(SimpleNamespace(dimension="bogus_dim", score=3.0, confidence=0.8))
    with pytest.raises(ValueError, match="Missing dimension"):
        ve_mod._validate_dim_scores(fake_dims)  # type: ignore[arg-type]

    # Cover apply_whatif with delta on differentiation and missing dimension in new_dim_scores
    profile = _make_profile("portfolio")
    dim_scores = _make_dim_scores()
    gates = _passing_gates(diff_score=2.0)
    orig = compute_verdict("idea_cov", 1, "run_cov", profile, dim_scores, gates, cfg)
    updated = apply_whatif(
        orig,
        {"dimension": "differentiation", "delta": 1.5},
        profile,
        dim_scores,
        gates,
        cfg,
    )
    assert updated.version == 2
    assert any(s.dimension == "differentiation" and s.score == 4.5 for s in updated.scores)

    with pytest.raises(ValueError, match="not found in new_dim_scores"):
        apply_whatif(orig, {"dimension": "competition", "delta": 0.5}, profile, [d for d in dim_scores if d.dimension != "competition"] + [dim_scores[0]], gates, cfg)

    # Cover EngineConfigModel.to_dataclass() via POST /verdict with explicit config
    test_client = TestClient(main_mod.app)
    payload = {
        "idea_id": "idea_cfg",
        "version": 1,
        "run_id": "run_cfg",
        "profile": profile.model_dump(mode="json"),
        "dimension_scores": [d.model_dump(mode="json") for d in dim_scores],
        "gates": gates.__dict__,
        "config": {
            "weights": cfg.weights,
            "T_go": 70.0,
            "T_no": 50.0,
            "floor": 1.5,
            "profile_weights_version": "w2",
            "rubric_version": "r5",
            "engine_version": "m11@v1",
        },
    }
    resp = test_client.post("/verdict", json=payload)
    assert resp.status_code == 200


def test_apply_whatif_error_cases() -> None:
    profile = _make_profile("portfolio")
    dim_scores = _make_dim_scores()
    gates = _passing_gates()
    cfg = default_config_for_goal("portfolio")
    orig = compute_verdict("idea_err", 1, "run_err", profile, dim_scores, gates, cfg)

    with pytest.raises(ValueError, match="Unknown dimension"):
        apply_whatif(orig, {"dimension": "nonexistent", "new_score": 3.0}, profile, dim_scores, gates, cfg)

    with pytest.raises(ValueError, match="new_score"):
        apply_whatif(orig, {"dimension": "competition"}, profile, dim_scores, gates, cfg)
