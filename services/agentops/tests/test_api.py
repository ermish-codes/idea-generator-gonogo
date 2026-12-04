"""FastAPI TestClient tests for M13 AgenticOps endpoints."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.agentops.src.main import app


def test_trace_post_and_get(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    with TestClient(app) as client:
        r_post = client.post(
            "/trace",
            json={
                "run_id": "run_api_1",
                "step_id": 1,
                "agent": "demand_pain",
                "kind": "llm_call",
                "tokens_in": 100,
                "tokens_out": 20,
                "cost_usd": 0.002,
                "latency_ms": 120,
                "retries": 0,
                "cache_hit": False,
                "ts": "2026-12-04T12:00:00Z",
            },
        )
        assert r_post.status_code == 200
        assert r_post.json() == {"ok": True}

        r_get = client.get("/runs/run_api_1/trace")
        assert r_get.status_code == 200
        assert len(r_get.json()) == 1
        assert len(client.get("/runs").json()) == 1


def test_replay_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    with TestClient(app) as client:
        client.post(
            "/trace",
            json={
                "run_id": "run_rep_api",
                "step_id": 1,
                "agent": "risk",
                "kind": "decision",
                "output": {"verdict": "GO", "score": 75.0},
                "cost_usd": 0.01,
                "latency_ms": 50,
                "ts": "2026-12-04T12:00:00Z",
            },
        )
        r = client.post("/replay", json={"run_id": "run_rep_api"})
        assert r.status_code == 200
        assert r.json()["steps"] == 1
        assert r.json()["agents_used"] == ["risk"]


def test_budget_full_lifecycle() -> None:
    with TestClient(app) as client:
        assert client.post("/budget/start", json={"run_id": "run_b_api"}).status_code == 200
        rec = client.post(
            "/budget/record",
            json={
                "run_id": "run_b_api",
                "tokens_in": 100,
                "tokens_out": 50,
                "cost_usd": 0.05,
                "pages": 2,
            },
        )
        assert rec.status_code == 200
        assert rec.json()["spent_usd"] == pytest.approx(0.05)

        chk = client.post("/budget/check", json={"run_id": "run_b_api"})
        assert chk.status_code == 200
        assert chk.json()["ok"] is True

        summary = client.get("/budget/run_b_api/summary")
        assert summary.status_code == 200
        assert summary.json()["pages"] == 2


def test_drift_report_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    with TestClient(app) as client:
        r = client.get("/drift-report?window_days=7")
        assert r.status_code == 200
        assert "verdict_distribution" in r.json()


def test_dashboard_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    with TestClient(app) as client:
        r = client.get("/dashboard")
        assert r.status_code == 200
        body = r.json()
        assert "cost_per_verdict" in body
        assert "cache_hit_rate" in body
        assert "verdict_distribution" in body


def test_metrics_endpoint_returns_prometheus_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    monkeypatch.delenv("REDIS_URL", raising=False)
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/ready").json() == {"status": "ready"}
        r = client.get("/metrics")
        assert r.status_code == 200
        assert "agentops_steps_total" in r.text
        assert "agentops_verdict_latency_seconds" in r.text
