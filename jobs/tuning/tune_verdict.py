"""Verdict threshold and weight-preset grid-search tuning tool."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.dimension_score import DimensionScore
from schemas.labeled_idea import LabeledIdea
from services.verdict.src.verdict_engine import (
    DEFAULT_THRESHOLDS,
    DEFAULT_VERSIONS,
    DIMENSIONS,
    WEIGHT_PRESETS,
    EngineConfig,
    GateInputs,
    compute_verdict,
)

VERDICT_LABELS: tuple[str, ...] = (
    "GO",
    "PIVOT",
    "NO-GO",
    "INSUFFICIENT_EVIDENCE",
)


def _empty_confusion_matrix() -> dict[str, dict[str, int]]:
    return {
        human: {system: 0 for system in VERDICT_LABELS}
        for human in VERDICT_LABELS
    }


def _build_dim_scores(item: LabeledIdea) -> list[DimensionScore]:
    scores_map = item.human_dimension_scores or {d: 2.5 for d in DIMENSIONS}
    return [
        DimensionScore(
            dimension=d,  # type: ignore[arg-type]
            score=float(scores_map.get(d, 2.5)),
            confidence=0.85,
            evidence_ids=[f"tune_ev_{item.id}_{d}"],
            reason=f"Tuning score for {d}",
            rubric_version=DEFAULT_VERSIONS["rubric_version"],
            model="tuning-harness",
        )
        for d in DIMENSIONS
    ]


def _build_gate_inputs(item: LabeledIdea, dim_scores: list[DimensionScore]) -> GateInputs:
    is_thin = item.category == "thin_evidence"
    avail_hours = float(
        item.profile.hours_per_week * item.profile.weeks_available * item.profile.team_size
    )
    diff_score = next(
        (s.score for s in dim_scores if s.dimension == "differentiation"), 3.0
    )
    return GateInputs(
        n_independent_sources=1 if is_thin else 4,
        n_platforms=1 if is_thin else 2,
        estimated_effort_hours=80.0,
        available_hours=avail_hours,
        has_legal_or_safety_blocker=False,
        blocker_name=None,
        has_same_user_clone=False,
        clone_product_name=None,
        differentiation_score=diff_score,
    )


def _evaluate_combo(
    items: list[LabeledIdea],
    preset_name: str,
    T_go: float,
    T_no: float,
    floor: float,
) -> dict[str, Any]:
    weights = WEIGHT_PRESETS.get(preset_name, WEIGHT_PRESETS["portfolio"])
    cfg = EngineConfig(
        weights=dict(weights),
        T_go=float(T_go),
        T_no=float(T_no),
        floor=float(floor),
        profile_weights_version=DEFAULT_VERSIONS["profile_weights_version"],
        rubric_version=DEFAULT_VERSIONS["rubric_version"],
        engine_version=DEFAULT_VERSIONS["engine_version"],
    )

    matrix = _empty_confusion_matrix()
    matches = 0
    false_positive_go = 0
    false_negative_go = 0
    missed_go_ids: list[str] = []
    wrong_go_ids: list[str] = []

    for item in items:
        dim_scores = _build_dim_scores(item)
        gates = _build_gate_inputs(item, dim_scores)
        verdict = compute_verdict(
            idea_id=item.id,
            version=1,
            run_id=f"tune_{item.id}",
            profile=item.profile,
            dim_scores=dim_scores,
            gates=gates,
            config=cfg,
        )
        human_v = item.human_verdict
        sys_v = verdict.verdict

        matrix[human_v][sys_v] = matrix[human_v].get(sys_v, 0) + 1
        if human_v == sys_v:
            matches += 1
        if sys_v == "GO" and human_v == "NO-GO":
            false_positive_go += 1
            wrong_go_ids.append(item.id)
        if sys_v == "NO-GO" and human_v == "GO":
            false_negative_go += 1
            missed_go_ids.append(item.id)

    n_ideas = len(items)
    agreement = round(matches / n_ideas, 4) if n_ideas > 0 else 0.0
    return {
        "weights": preset_name,
        "T_go": T_go,
        "T_no": T_no,
        "floor": floor,
        "agreement": agreement,
        "confusion_matrix": matrix,
        "false_positive_go": false_positive_go,
        "false_negative_go": false_negative_go,
        "missed_go_ids": missed_go_ids,
        "wrong_go_ids": wrong_go_ids,
    }


def _render_confusion_markdown(title: str, stats: dict[str, Any]) -> str:
    matrix: dict[str, dict[str, int]] = stats["confusion_matrix"]
    lines = [
        f"# {title}",
        "",
        f"- **Weights preset**: `{stats['weights']}`",
        f"- **Thresholds**: `T_go={stats['T_go']}`, `T_no={stats['T_no']}`, `floor={stats['floor']}`",
        f"- **Agreement**: `{stats['agreement']:.4f}`",
        f"- **False positive GO (system=GO, human=NO-GO)**: `{stats['false_positive_go']}`",
        f"- **False negative GO (system=NO-GO, human=GO)**: `{stats['false_negative_go']}`",
        "",
        "| Human \\ System | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for human in VERDICT_LABELS:
        row = matrix.get(human, {})
        cells = [str(row.get(sys_lbl, 0)) for sys_lbl in VERDICT_LABELS]
        lines.append(f"| {human} | " + " | ".join(cells) + " |")
    lines.append("")
    return "\n".join(lines)


def _render_comparison_markdown(
    baseline: dict[str, Any],
    best: dict[str, Any],
    recommendation: dict[str, Any],
) -> str:
    agreement_delta = round(best["agreement"] - baseline["agreement"], 4)
    fp_delta = best["false_positive_go"] - baseline["false_positive_go"]
    fn_delta = best["false_negative_go"] - baseline["false_negative_go"]

    lines = [
        "# Verdict Tuning: Before vs After Comparison",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Baseline | Tuned Best | Delta |",
        "| --- | ---: | ---: | ---: |",
        f"| Weights Preset | `{baseline['weights']}` | `{best['weights']}` | - |",
        f"| `T_go` | {baseline['T_go']} | {best['T_go']} | {best['T_go'] - baseline['T_go']:+g} |",
        f"| `T_no` | {baseline['T_no']} | {best['T_no']} | {best['T_no'] - baseline['T_no']:+g} |",
        f"| `floor` | {baseline['floor']} | {best['floor']} | {best['floor'] - baseline['floor']:+g} |",
        f"| Agreement | {baseline['agreement']:.4f} | {best['agreement']:.4f} | {agreement_delta:+.4f} |",
        f"| False Positive GO | {baseline['false_positive_go']} | {best['false_positive_go']} | {fp_delta:+d} |",
        f"| False Negative GO | {baseline['false_negative_go']} | {best['false_negative_go']} | {fn_delta:+d} |",
        "",
        "## Recommendation",
        "",
        f"- **Action**: `{recommendation['action']}`",
        f"- **Expected Agreement Gain**: `{recommendation['expected_agreement_gain']:+.4f}`",
        f"- **Rationale**: {best['rationale']}",
        "",
        "## Before Confusion Matrix (Human rows vs System columns)",
        "",
        "| Human \\ System | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for human in VERDICT_LABELS:
        row = baseline["confusion_matrix"].get(human, {})
        cells = [str(row.get(sys_lbl, 0)) for sys_lbl in VERDICT_LABELS]
        lines.append(f"| {human} | " + " | ".join(cells) + " |")

    lines.extend(
        [
            "",
            "## After Confusion Matrix (Human rows vs System columns)",
            "",
            "| Human \\ System | GO | PIVOT | NO-GO | INSUFFICIENT_EVIDENCE |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for human in VERDICT_LABELS:
        row = best["confusion_matrix"].get(human, {})
        cells = [str(row.get(sys_lbl, 0)) for sys_lbl in VERDICT_LABELS]
        lines.append(f"| {human} | " + " | ".join(cells) + " |")
    lines.append("")
    return "\n".join(lines)


def _build_rationale(baseline: dict[str, Any], best: dict[str, Any]) -> str:
    if (
        best["agreement"] == baseline["agreement"]
        and best["false_positive_go"] == baseline["false_positive_go"]
    ):
        return (
            "Baseline parameters already achieve the highest agreement without "
            "increasing false_positive_go."
        )
    parts: list[str] = []
    if best["agreement"] > baseline["agreement"]:
        parts.append(
            f"Higher agreement ({best['agreement']:.4f} vs {baseline['agreement']:.4f})"
        )
    else:
        parts.append(f"Matches baseline agreement ({best['agreement']:.4f})")
    if best["false_positive_go"] < baseline["false_positive_go"]:
        parts.append(
            f"lower false_positive_go ({best['false_positive_go']} vs {baseline['false_positive_go']})"
        )
    elif best["false_positive_go"] == baseline["false_positive_go"]:
        parts.append(f"preserves false_positive_go={best['false_positive_go']}")
    return (
        f"{' with '.join(parts)}; "
        f"T_go={best['T_go']}, T_no={best['T_no']}, floor={best['floor']} "
        f"under preset '{best['weights']}'."
    )


def tune(
    labelled_set_path: str,
    out_dir: str = "eval/tuning",
    presets: list[str] | None = None,
    T_go_grid: list[float] | None = None,
    T_no_grid: list[float] | None = None,
    floor_grid: list[float] | None = None,
) -> dict[str, Any]:
    """Grid-search verdict thresholds and presets against a labelled idea set."""
    raw_items = json.loads(Path(labelled_set_path).read_text(encoding="utf-8"))
    items = [LabeledIdea.model_validate(raw) for raw in raw_items]

    active_presets = presets if presets is not None else list(WEIGHT_PRESETS.keys())
    active_t_go = T_go_grid if T_go_grid is not None else [60.0, 65.0, 70.0, 75.0, 80.0]
    active_t_no = T_no_grid if T_no_grid is not None else [40.0, 45.0, 50.0, 55.0, 60.0]
    active_floor = floor_grid if floor_grid is not None else [1.0, 1.5, 2.0]

    baseline_preset = "portfolio" if "portfolio" in WEIGHT_PRESETS else active_presets[0]
    baseline = _evaluate_combo(
        items=items,
        preset_name=baseline_preset,
        T_go=float(DEFAULT_THRESHOLDS["T_go"]),
        T_no=float(DEFAULT_THRESHOLDS["T_no"]),
        floor=float(DEFAULT_THRESHOLDS["floor"]),
    )

    grid_results: list[dict[str, Any]] = []
    for preset_name in active_presets:
        for t_go in active_t_go:
            for t_no in active_t_no:
                if t_no >= t_go:
                    continue
                for flr in active_floor:
                    grid_results.append(
                        _evaluate_combo(
                            items=items,
                            preset_name=preset_name,
                            T_go=float(t_go),
                            T_no=float(t_no),
                            floor=float(flr),
                        )
                    )

    if not grid_results:
        grid_results.append(dict(baseline))

    # Maximize agreement, then minimize false_positive_go (worst error per spec),
    # then minimize false_negative_go, with deterministic parameter tie-breaking.
    grid_results.sort(
        key=lambda r: (
            -float(r["agreement"]),
            int(r["false_positive_go"]),
            int(r["false_negative_go"]),
            float(r["T_go"]),
            float(r["T_no"]),
            float(r["floor"]),
            str(r["weights"]),
        )
    )

    best_raw = grid_results[0]
    best = dict(best_raw)
    best["rationale"] = _build_rationale(baseline, best)

    gain = round(float(best["agreement"]) - float(baseline["agreement"]), 4)
    should_update = (
        float(best["agreement"]) > float(baseline["agreement"])
        or (
            float(best["agreement"]) == float(baseline["agreement"])
            and int(best["false_positive_go"]) < int(baseline["false_positive_go"])
        )
    )
    recommendation: dict[str, Any] = {
        "action": "update_config" if should_update else "keep_baseline",
        "config_changes": {
            "thresholds.T_go": best["T_go"],
            "thresholds.T_no": best["T_no"],
            "thresholds.floor": best["floor"],
        },
        "expected_agreement_gain": gain,
    }

    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "n_ideas": len(items),
        "baseline": baseline,
        "best": best,
        "grid_results": grid_results,
        "recommendation": recommendation,
    }

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    (out_path / "best_config.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    (out_path / "before_confusion_matrix.md").write_text(
        _render_confusion_markdown("Before Tuning Confusion Matrix", baseline),
        encoding="utf-8",
    )
    (out_path / "after_confusion_matrix.md").write_text(
        _render_confusion_markdown("After Tuning Confusion Matrix", best),
        encoding="utf-8",
    )
    (out_path / "before_after_comparison.md").write_text(
        _render_comparison_markdown(baseline, best, recommendation),
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Grid-search verdict thresholds against a labelled dataset."
    )
    parser.add_argument("--labelled-set", required=True, type=str)
    parser.add_argument("--out-dir", default="eval/tuning", type=str)
    parser.add_argument("--presets", nargs="*", default=None)
    args = parser.parse_args(argv)

    report = tune(
        labelled_set_path=args.labelled_set,
        out_dir=args.out_dir,
        presets=args.presets,
    )
    best = report["best"]
    rec = report["recommendation"]
    print(
        f"Tuned {report['n_ideas']} ideas: best={best['weights']} "
        f"T_go={best['T_go']} T_no={best['T_no']} floor={best['floor']} "
        f"agreement={best['agreement']:.4f} fp_go={best['false_positive_go']} "
        f"action={rec['action']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
