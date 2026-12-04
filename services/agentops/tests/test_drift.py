"""Unit tests for drift report generator."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.trace import TraceRecord
from services.agentops.src.drift import compute_drift
from services.agentops.src.trace_writer import write_trace


def _verdict_trace(
    run_id: str,
    verdict: str,
    score: float,
    age_days: float = 2.0,
    niche: str = "devtools",
) -> TraceRecord:
    return TraceRecord(
        run_id=run_id,
        step_id=1,
        agent="verdict_engine",
        kind="decision",
        output={
            "verdict": verdict,
            "score": score,
            "niche_tag": niche,
            "evidence_age_days": age_days,
        },
        ts=datetime(2026, 12, 4, 12, 0, 0, tzinfo=UTC),
    )


def test_compute_drift_basic_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("TRACE_DIR", str(trace_dir))
    write_trace(_verdict_trace("run_d1", "GO", 75.0))
    write_trace(_verdict_trace("run_d2", "PIVOT", 62.0, niche="edtech"))

    report = compute_drift(window_days=7, snapshot_path=tmp_path / "snap.json")
    assert report["n_runs"] == 2
    assert report["verdict_distribution"]["GO"] == 1
    assert report["verdict_distribution"]["PIVOT"] == 1
    assert report["niche_coverage"] == {"devtools": 1, "edtech": 1}
    assert report["mean_score"] == pytest.approx(68.5)


def test_drift_alert_when_shift_over_10_percent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("TRACE_DIR", str(trace_dir))
    snap = tmp_path / "snap.json"
    snap.write_text(
        json.dumps(
            {
                "verdict_shares": {"GO": 0.8, "PIVOT": 0.2, "NO-GO": 0.0, "INSUFFICIENT_EVIDENCE": 0.0},
                "mean_score": 74.0,
            }
        ),
        encoding="utf-8",
    )
    write_trace(_verdict_trace("run_s1", "NO-GO", 35.0))
    report = compute_drift(window_days=7, snapshot_path=snap)
    assert any("shifted >10%" in a for a in report["alerts"])


def test_drift_alert_when_freshness_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("TRACE_DIR", str(trace_dir))
    write_trace(_verdict_trace("run_stale", "GO", 72.0, age_days=12.0))
    report = compute_drift(window_days=7, snapshot_path=tmp_path / "snap.json")
    assert "evidence avg age > 7 days" in report["alerts"]


def test_drift_snapshot_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    trace_dir = tmp_path / "traces"
    monkeypatch.setenv("TRACE_DIR", str(trace_dir))
    snap = tmp_path / "snap.json"
    write_trace(_verdict_trace("run_up", "GO", 80.0))
    compute_drift(window_days=7, snapshot_path=snap, update_snapshot=True)
    assert snap.is_file()
    saved = json.loads(snap.read_text(encoding="utf-8"))
    assert saved["verdict_shares"]["GO"] == 1.0
