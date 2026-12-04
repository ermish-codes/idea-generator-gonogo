"""Deterministic Verdict Engine (M11).

Pure, reproducible evaluation of 6-dimension idea scores, hard gates,
confidence, challenge penalties, sensitivity analysis, and what-if simulations.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

# Ensure repository root is importable when running from services/verdict directly.
_PARENTS = Path(__file__).resolve().parents
_REPO_ROOT = _PARENTS[3] if len(_PARENTS) > 3 else _PARENTS[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.dimension_score import DimensionScore
from schemas.profile import StudentProfile
from schemas.verdict import (
    GateResult,
    Sensitivity,
    Stability,
    Verdict,
    VerdictLabel,
    Versions,
    WhatWouldMakeGo,
)

DIMENSIONS: tuple[str, ...] = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
FIRST_FIVE_DIMENSIONS: tuple[str, ...] = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
)

_FALLBACK_WEIGHT_PRESETS: dict[str, dict[str, float]] = {
    "startup": {
        "demand_pain": 25.0,
        "competition": 20.0,
        "differentiation": 20.0,
        "feasibility": 15.0,
        "risk": 15.0,
        "learning": 5.0,
    },
    "portfolio": {
        "demand_pain": 15.0,
        "competition": 15.0,
        "differentiation": 15.0,
        "feasibility": 25.0,
        "risk": 10.0,
        "learning": 20.0,
    },
    "course_project": {
        "demand_pain": 10.0,
        "competition": 10.0,
        "differentiation": 15.0,
        "feasibility": 35.0,
        "risk": 10.0,
        "learning": 20.0,
    },
}

_FALLBACK_THRESHOLDS: dict[str, float] = {
    "T_go": 70.0,
    "T_no": 50.0,
    "floor": 1.5,
}

_FALLBACK_VERSIONS: dict[str, str] = {
    "engine_version": "m11@v1",
    "rubric_version": "r5",
    "profile_weights_version": "w2",
}


def _load_config_yaml() -> tuple[
    dict[str, dict[str, float]],
    dict[str, float],
    dict[str, str],
]:
    config_path = _REPO_ROOT / "config" / "verdict_config.yaml"
    if not config_path.is_file():
        return (
            {k: dict(v) for k, v in _FALLBACK_WEIGHT_PRESETS.items()},
            dict(_FALLBACK_THRESHOLDS),
            dict(_FALLBACK_VERSIONS),
        )

    raw_data: Any = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw_data, dict):
        return (
            {k: dict(v) for k, v in _FALLBACK_WEIGHT_PRESETS.items()},
            dict(_FALLBACK_THRESHOLDS),
            dict(_FALLBACK_VERSIONS),
        )

    raw_weights = raw_data.get("weights", _FALLBACK_WEIGHT_PRESETS)
    weights: dict[str, dict[str, float]] = {
        str(preset): {str(dim): float(val) for dim, val in dims.items()}
        for preset, dims in raw_weights.items()
    }

    raw_thresh = raw_data.get("thresholds", _FALLBACK_THRESHOLDS)
    thresholds: dict[str, float] = {
        "T_go": float(raw_thresh.get("T_go", _FALLBACK_THRESHOLDS["T_go"])),
        "T_no": float(raw_thresh.get("T_no", _FALLBACK_THRESHOLDS["T_no"])),
        "floor": float(raw_thresh.get("floor", _FALLBACK_THRESHOLDS["floor"])),
    }

    versions: dict[str, str] = {
        "engine_version": str(raw_data.get("engine_version", _FALLBACK_VERSIONS["engine_version"])),
        "rubric_version": str(raw_data.get("rubric_version", _FALLBACK_VERSIONS["rubric_version"])),
        "profile_weights_version": str(
            raw_data.get("profile_weights_version", _FALLBACK_VERSIONS["profile_weights_version"])
        ),
    }
    return weights, thresholds, versions


WEIGHT_PRESETS: dict[str, dict[str, float]]
DEFAULT_THRESHOLDS: dict[str, float]
DEFAULT_VERSIONS: dict[str, str]
WEIGHT_PRESETS, DEFAULT_THRESHOLDS, DEFAULT_VERSIONS = _load_config_yaml()

for _preset_name, _preset_weights in WEIGHT_PRESETS.items():
    assert abs(sum(_preset_weights.values()) - 100.0) < 1e-6, (
        f"Weight preset '{_preset_name}' must sum to 100, got {sum(_preset_weights.values())}"
    )


@dataclass
class EngineConfig:
    """Configuration parameters for a verdict evaluation run."""

    weights: dict[str, float]
    T_go: float
    T_no: float
    floor: float
    profile_weights_version: str
    rubric_version: str
    engine_version: str


@dataclass
class GateInputs:
    """Inputs required to evaluate the four hard gates."""

    n_independent_sources: int
    n_platforms: int
    estimated_effort_hours: float
    available_hours: float
    has_legal_or_safety_blocker: bool
    blocker_name: str | None
    has_same_user_clone: bool
    clone_product_name: str | None
    differentiation_score: float


def default_config_for_goal(goal: str) -> EngineConfig:
    """Build a default EngineConfig for a student goal preset."""
    preset = WEIGHT_PRESETS.get(goal, WEIGHT_PRESETS["portfolio"])
    return EngineConfig(
        weights=dict(preset),
        T_go=DEFAULT_THRESHOLDS["T_go"],
        T_no=DEFAULT_THRESHOLDS["T_no"],
        floor=DEFAULT_THRESHOLDS["floor"],
        profile_weights_version=DEFAULT_VERSIONS["profile_weights_version"],
        rubric_version=DEFAULT_VERSIONS["rubric_version"],
        engine_version=DEFAULT_VERSIONS["engine_version"],
    )


def evaluate_gates(
    gates: GateInputs,
) -> tuple[GateResult, VerdictLabel | None, str | None]:
    """Evaluate all four hard gates and return first failure verdict/reason."""
    evidence_pass = gates.n_independent_sources >= 3 and gates.n_platforms >= 2
    feasibility_pass = gates.available_hours >= gates.estimated_effort_hours
    risk_pass = not gates.has_legal_or_safety_blocker
    duplicate_pass = (not gates.has_same_user_clone) or (gates.differentiation_score >= 3.0)

    gate_result = GateResult(
        evidence="pass" if evidence_pass else "fail",
        feasibility="pass" if feasibility_pass else "fail",
        risk="pass" if risk_pass else "fail",
        duplicate="pass" if duplicate_pass else "fail",
    )

    if not evidence_pass:
        return (
            gate_result,
            "INSUFFICIENT_EVIDENCE",
            (
                f"evidence gate: {gates.n_independent_sources} sources on "
                f"{gates.n_platforms} platforms (need 3 on 2)"
            ),
        )
    if not feasibility_pass:
        return (
            gate_result,
            "NO-GO",
            f"hours gap: need {gates.estimated_effort_hours:g} h, have {gates.available_hours:g} h",
        )
    if not risk_pass:
        blocker = gates.blocker_name or "unspecified"
        return (gate_result, "NO-GO", f"risk blocker: {blocker}")
    if not duplicate_pass:
        clone_name = gates.clone_product_name or "existing product"
        return (
            gate_result,
            "NO-GO",
            f"duplicate of {clone_name} and differentiation < 3",
        )

    return (gate_result, None, None)


def weighted_score(scores: dict[str, float], weights: dict[str, float]) -> float:
    """Map [0, 5] dimension scores with weights summing to 100 into [0, 100]."""
    total = sum(weights[d] * scores[d] for d in DIMENSIONS) / 5.0
    return round(total, 2)


def compute_confidence(dim_scores: list[DimensionScore], n_sources: int) -> float:
    """Compute overall confidence from dimension confidences and source count."""
    mean_conf = sum(s.confidence for s in dim_scores) / len(dim_scores)
    return round(0.7 * mean_conf + 0.3 * min(1.0, n_sources / 5.0), 3)


def apply_challenge_penalties(
    scores: dict[str, float],
    confidences: dict[str, float],
    objections: list[dict[str, Any]],
) -> tuple[dict[str, float], dict[str, float]]:
    """Apply evidence-backed accepted critic objections to scores and confidences."""
    deductions: dict[str, float] = {d: 0.0 for d in DIMENSIONS}
    for obj in objections:
        if not (obj.get("accepted") and obj.get("backed_by_evidence")):
            continue
        dim = str(obj["dimension"])
        if dim not in scores:
            continue
        remaining = 1.0 - deductions.get(dim, 0.0)
        if remaining > 0.0:
            delta = min(0.5, remaining)
            deductions[dim] = deductions.get(dim, 0.0) + delta
            scores[dim] = round(max(0.0, scores[dim] - delta), 4)
        confidences[dim] = round(max(0.0, confidences[dim] - 0.1), 4)
    return scores, confidences


def _base_verdict_rule(
    score_0_100: float,
    scores: dict[str, float],
    config: EngineConfig,
) -> tuple[VerdictLabel, str | None]:
    floor_breach = any(scores[d] < config.floor for d in FIRST_FIVE_DIMENSIONS)
    if score_0_100 >= config.T_go and not floor_breach:
        return "GO", None
    if score_0_100 >= config.T_no or floor_breach:
        weakest = min(FIRST_FIVE_DIMENSIONS, key=lambda d: scores[d])
        return "PIVOT", weakest
    return "NO-GO", None


def run_sensitivity(
    scores: dict[str, float],
    confidences: dict[str, float],
    config: EngineConfig,
) -> tuple[Stability, int, list[dict[str, str]]]:
    """Perturb weights (+/-20%) and least-confident score (+/-1.0) to assess stability."""
    base_score = weighted_score(scores, config.weights)
    base_verdict, _ = _base_verdict_rule(base_score, scores, config)
    flips: list[dict[str, str]] = []

    for dim in DIMENSIONS:
        w_dim = config.weights[dim]
        other_dims = [d for d in DIMENSIONS if d != dim]
        other_sum = sum(config.weights[d] for d in other_dims)
        delta_w = w_dim * 0.2

        for label, sign in ((f"weight:{dim}*0.8", -1.0), (f"weight:{dim}*1.2", 1.0)):
            perturbed_weights = dict(config.weights)
            perturbed_weights[dim] = w_dim + sign * delta_w
            for other in other_dims:
                share = (config.weights[other] / other_sum) if other_sum > 0 else (1.0 / len(other_dims))
                perturbed_weights[other] = config.weights[other] - sign * delta_w * share

            p_score = weighted_score(scores, perturbed_weights)
            p_verdict, _ = _base_verdict_rule(p_score, scores, config)
            if p_verdict != base_verdict:
                flips.append({"perturbation": label, "new_verdict": p_verdict})

    least_conf_dim = min(DIMENSIONS, key=lambda d: confidences[d])
    for label, delta_s in ((f"score:{least_conf_dim}-1.0", -1.0), (f"score:{least_conf_dim}+1.0", 1.0)):
        perturbed_scores = dict(scores)
        perturbed_scores[least_conf_dim] = min(5.0, max(0.0, scores[least_conf_dim] + delta_s))
        p_score = weighted_score(perturbed_scores, config.weights)
        p_verdict, _ = _base_verdict_rule(p_score, perturbed_scores, config)
        if p_verdict != base_verdict:
            flips.append({"perturbation": label, "new_verdict": p_verdict})

    flipped = len(flips)
    stability: Stability = "BORDERLINE" if flipped > 0 else "STABLE"
    return stability, flipped, flips


def decide_verdict(
    score_0_100: float,
    scores: dict[str, float],
    confidence: float,
    config: EngineConfig,
    confidences: dict[str, float] | None = None,
    *,
    run_sens: bool = True,
) -> tuple[VerdictLabel, str | None, Stability, dict[str, Any]]:
    """Determine verdict label, weakest dimension, stability, and sensitivity details."""
    if confidence < 0.5:
        return (
            "INSUFFICIENT_EVIDENCE",
            None,
            "STABLE",
            {"reason": "confidence below 0.5", "runs": 0, "flipped": 0, "flips": []},
        )

    base_verdict, weakest = _base_verdict_rule(score_0_100, scores, config)
    if not run_sens:
        return (base_verdict, weakest, "STABLE", {"runs": 0, "flipped": 0, "flips": []})

    eff_confidences = (
        dict(confidences)
        if confidences is not None
        else {d: confidence for d in DIMENSIONS}
    )
    stability, flipped, flips = run_sensitivity(scores, eff_confidences, config)
    total_runs = len(DIMENSIONS) * 2 + 2
    return (
        base_verdict,
        weakest,
        stability,
        {"runs": total_runs, "flipped": flipped, "flips": flips},
    )


def what_would_make_go(
    idea_id: str,
    version: int,
    run_id: str,
    profile: StudentProfile,
    dim_scores: list[DimensionScore],
    gates: GateInputs,
    config: EngineConfig,
) -> list[WhatWouldMakeGo]:
    """Find minimal single-dimension score increases that achieve a STABLE GO."""
    _ = (idea_id, version, run_id, profile)
    scores: dict[str, float] = {str(s.dimension): s.score for s in dim_scores}
    confidences: dict[str, float] = {str(s.dimension): s.confidence for s in dim_scores}
    confidence = compute_confidence(dim_scores, gates.n_independent_sources)

    candidates: list[tuple[float, WhatWouldMakeGo]] = []
    for dim in DIMENSIONS:
        cur = scores[dim]
        step = 0.5
        while step <= 5.0 + 1e-9:
            target = cur + step
            if target > 5.0 + 1e-9:
                break
            new_scores = dict(scores)
            new_scores[dim] = min(5.0, round(target, 2))
            overall = weighted_score(new_scores, config.weights)
            new_verdict, _, stability, _ = decide_verdict(
                overall,
                new_scores,
                confidence,
                config,
                confidences=confidences,
                run_sens=True,
            )
            if new_verdict == "GO" and stability == "STABLE":
                candidates.append(
                    (
                        step,
                        WhatWouldMakeGo(
                            change=f"raise {dim} from {cur:.1f} to {new_scores[dim]:.1f}",
                            new_score=overall,
                            new_verdict="GO",
                        ),
                    )
                )
                break
            step += 0.5

    candidates.sort(key=lambda item: item[0])
    return [item for _, item in candidates]


def _validate_dim_scores(dim_scores: list[DimensionScore]) -> tuple[dict[str, float], dict[str, float]]:
    if len(dim_scores) != len(DIMENSIONS):
        raise ValueError(
            f"Expected exactly {len(DIMENSIONS)} dimension scores, got {len(dim_scores)}"
        )
    scores: dict[str, float] = {}
    confidences: dict[str, float] = {}
    for item in dim_scores:
        if item.dimension in scores:
            raise ValueError(f"Duplicate dimension score: '{item.dimension}'")
        scores[item.dimension] = item.score
        confidences[item.dimension] = item.confidence

    missing = set(DIMENSIONS) - set(scores.keys())
    if missing:
        raise ValueError(f"Missing dimension scores: {sorted(missing)}")
    return scores, confidences


def compute_verdict(
    idea_id: str,
    version: int,
    run_id: str,
    profile: StudentProfile,
    dim_scores: list[DimensionScore],
    gates: GateInputs,
    config: EngineConfig,
) -> Verdict:
    """Run the full deterministic verdict pipeline."""
    scores, confidences = _validate_dim_scores(dim_scores)
    assert set(scores.keys()) == set(DIMENSIONS)

    gate_result, forced_verdict, _ = evaluate_gates(gates)
    confidence = compute_confidence(dim_scores, gates.n_independent_sources)
    versions = Versions(
        engine=config.engine_version,
        rubrics=config.rubric_version,
        profile_weights=config.profile_weights_version,
    )
    thresholds = {
        "T_go": config.T_go,
        "T_no": config.T_no,
        "floor": config.floor,
    }

    if forced_verdict is not None:
        return Verdict(
            idea_id=idea_id,
            version=version,
            run_id=run_id,
            verdict=forced_verdict,
            stability="STABLE",
            score=0.0,
            confidence=confidence,
            gates=gate_result,
            weights=dict(config.weights),
            thresholds=thresholds,
            scores=list(dim_scores),
            weakest_dimension=None,
            what_would_make_go=[],
            sensitivity=Sensitivity(runs=0, flipped=0),
            versions=versions,
        )

    score = weighted_score(scores, config.weights)
    verdict_label, weakest, stability, sens_detail = decide_verdict(
        score,
        scores,
        confidence,
        config,
        confidences=confidences,
        run_sens=True,
    )
    wwmg = (
        what_would_make_go(idea_id, version, run_id, profile, dim_scores, gates, config)
        if verdict_label in ("PIVOT", "NO-GO")
        else []
    )
    return Verdict(
        idea_id=idea_id,
        version=version,
        run_id=run_id,
        verdict=verdict_label,
        stability=stability,
        score=score,
        confidence=confidence,
        gates=gate_result,
        weights=dict(config.weights),
        thresholds=thresholds,
        scores=list(dim_scores),
        weakest_dimension=weakest,
        what_would_make_go=wwmg,
        sensitivity=Sensitivity(
            runs=int(sens_detail.get("runs", 0)),
            flipped=int(sens_detail.get("flipped", 0)),
        ),
        versions=versions,
    )


def apply_whatif(
    original_verdict: Verdict,
    change: dict[str, Any],
    profile: StudentProfile,
    new_dim_scores: list[DimensionScore],
    gates: GateInputs,
    config: EngineConfig,
) -> Verdict:
    """Apply a what-if score change, bump version, and recompute the verdict."""
    target_dim = str(change["dimension"])
    if target_dim not in DIMENSIONS:
        raise ValueError(f"Unknown dimension '{target_dim}'")

    updated_scores: list[DimensionScore] = []
    updated_gates = gates
    found = False

    for ds in new_dim_scores:
        if ds.dimension == target_dim:
            found = True
            if "new_score" in change:
                new_val = float(change["new_score"])
            elif "delta" in change:
                new_val = ds.score + float(change["delta"])
            else:
                raise ValueError("change dict must contain 'new_score' or 'delta'")
            new_val = min(5.0, max(0.0, new_val))
            updated_scores.append(ds.model_copy(update={"score": new_val}))
            if target_dim == "differentiation":
                updated_gates = replace(gates, differentiation_score=new_val)
        else:
            updated_scores.append(ds)

    if not found:
        raise ValueError(f"Dimension '{target_dim}' not found in new_dim_scores")

    return compute_verdict(
        idea_id=original_verdict.idea_id,
        version=original_verdict.version + 1,
        run_id=original_verdict.run_id,
        profile=profile,
        dim_scores=updated_scores,
        gates=updated_gates,
        config=config,
    )
