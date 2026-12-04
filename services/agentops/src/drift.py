"""Drift report generator comparing recent run verdicts against a stored snapshot."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.agentops.src.trace_writer import get_trace_dir, read_trace

DEFAULT_SNAPSHOT_PATH = _REPO_ROOT / "config" / "drift_snapshot.json"
_VERDICT_KEYS = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE")


def compute_drift(
    window_days: int = 7,
    snapshot_path: Path | None = None,
    update_snapshot: bool = False,
) -> dict[str, Any]:
    """Analyze trace JSONL files in the last window_days and compare to snapshot."""
    snap_path = snapshot_path or DEFAULT_SNAPSHOT_PATH
    trace_dir = get_trace_dir()
    cutoff = datetime.now(UTC) - timedelta(days=window_days)

    dist: dict[str, int] = {k: 0 for k in _VERDICT_KEYS}
    niche_coverage: dict[str, int] = {}
    scores: list[float] = []
    freshness_days: list[float] = []
    n_runs = 0

    for path in trace_dir.iterdir():
        if not (path.is_file() and path.suffix == ".jsonl"):
            continue
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
        if mtime < cutoff:
            continue
        n_runs += 1
        records = read_trace(path.stem)
        for rec in records:
            if isinstance(rec.output, dict):
                v = rec.output.get("verdict")
                if isinstance(v, str) and v in dist:
                    dist[v] += 1
                s = rec.output.get("score")
                if isinstance(s, (int, float)):
                    scores.append(float(s))
                niche = rec.output.get("niche_tag")
                if isinstance(niche, str) and niche:
                    niche_coverage[niche] = niche_coverage.get(niche, 0) + 1
                age = rec.output.get("evidence_age_days")
                if isinstance(age, (int, float)):
                    freshness_days.append(float(age))

    total_verdicts = sum(dist.values())
    cur_shares = {
        k: (dist[k] / total_verdicts if total_verdicts > 0 else 0.0)
        for k in _VERDICT_KEYS
    }
    mean_score = round(sum(scores) / len(scores), 2) if scores else 0.0
    avg_freshness = (
        round(sum(freshness_days) / len(freshness_days), 2)
        if freshness_days
        else 0.0
    )

    prev_shares: dict[str, float] = {k: 0.0 for k in _VERDICT_KEYS}
    prev_mean_score = mean_score
    if snap_path.is_file():
        snap_data = json.loads(snap_path.read_text(encoding="utf-8"))
        prev_shares = {
            k: float(snap_data.get("verdict_shares", {}).get(k, 0.0))
            for k in _VERDICT_KEYS
        }
        prev_mean_score = float(snap_data.get("mean_score", mean_score))

    distribution_shift = {
        k: round(cur_shares[k] - prev_shares[k], 4) for k in _VERDICT_KEYS
    }
    mean_score_delta = round(mean_score - prev_mean_score, 2)

    alerts: list[str] = []
    if snap_path.is_file():
        for k, delta in distribution_shift.items():
            if abs(delta) > 0.10:
                alerts.append(f"verdict distribution shifted >10% toward {k}")
    if avg_freshness > 7.0:
        alerts.append("evidence avg age > 7 days")

    if update_snapshot:
        snap_path.parent.mkdir(parents=True, exist_ok=True)
        snap_path.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(UTC).isoformat(),
                    "verdict_shares": cur_shares,
                    "mean_score": mean_score,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "window_days": window_days,
        "n_runs": n_runs,
        "verdict_distribution": dist,
        "distribution_shift": distribution_shift,
        "niche_coverage": niche_coverage,
        "data_freshness_days": avg_freshness,
        "mean_score": mean_score,
        "mean_score_delta": mean_score_delta,
        "alerts": alerts,
    }
