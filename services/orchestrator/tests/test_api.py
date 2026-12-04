"""FastAPI TestClient tests for M3 Orchestrator endpoints."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from schemas.profile import StudentProfile
from services.orchestrator.src import main as orch_main
from services.orchestrator.src.events import EventBus
from services.orchestrator.src.runner import RunManager
from services.orchestrator.src.state_machine import RunContext, RunState, WorkflowKind


def _setup_test_manager(
    monkeypatch: pytest.MonkeyPatch, fake_clients: Any
) -> tuple[RunManager, EventBus]:
    bus = EventBus()
    mgr = RunManager(fake_clients, bus)
    monkeypatch.setattr(orch_main, "manager", mgr)
    monkeypatch.setattr(orch_main, "bus", bus)
    return mgr, bus


def test_post_validate_returns_202(
    monkeypatch: pytest.MonkeyPatch,
    fake_clients: Any,
    sample_profile: StudentProfile,
) -> None:
    _setup_test_manager(monkeypatch, fake_clients)
    with TestClient(orch_main.app) as client:
        resp = client.post(
            "/validate",
            json={
                "idea_text": "Offline Python lab grader",
                "profile": sample_profile.model_dump(mode="json"),
            },
        )
        assert resp.status_code == 202
        assert resp.json()["run_id"].startswith("run_")


def test_get_run_returns_state(
    monkeypatch: pytest.MonkeyPatch,
    fake_clients: Any,
    sample_profile: StudentProfile,
) -> None:
    mgr, _ = _setup_test_manager(monkeypatch, fake_clients)
    ctx = RunContext("run_g1", WorkflowKind.VALIDATE, sample_profile, idea_text="Test")
    ctx.state = RunState.COMPLETED
    ctx.result = {"verdict": "GO"}
    mgr.runs["run_g1"] = ctx

    with TestClient(orch_main.app) as client:
        resp = client.get("/runs/run_g1")
        assert resp.status_code == 200
        assert resp.json()["state"] == "completed"
        assert client.get("/runs/unknown_99").status_code == 404


def test_events_endpoint_streams_sse(
    monkeypatch: pytest.MonkeyPatch,
    fake_clients: Any,
    sample_profile: StudentProfile,
) -> None:
    mgr, bus = _setup_test_manager(monkeypatch, fake_clients)
    ctx = RunContext("run_sse", WorkflowKind.VALIDATE, sample_profile)
    ctx.state = RunState.COMPLETED
    mgr.runs["run_sse"] = ctx
    asyncio.run(bus.publish("run_sse", {"type": "run_started", "workflow": "validate"}))
    asyncio.run(bus.publish("run_sse", {"type": "run_completed", "result": {"verdict": "GO"}}))

    with TestClient(orch_main.app) as client:
        resp = client.get("/runs/run_sse/events")
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]
        assert "run_completed" in resp.text


def test_approve_endpoint(
    monkeypatch: pytest.MonkeyPatch,
    fake_clients: Any,
    sample_profile: StudentProfile,
) -> None:
    mgr, _ = _setup_test_manager(monkeypatch, fake_clients)
    ctx = RunContext("run_ap", WorkflowKind.VALIDATE, sample_profile)
    ctx.state = RunState.WAITING_APPROVAL
    ctx.pending_approval = {"action": "deep_search", "cost_usd": 0.05}
    mgr.runs["run_ap"] = ctx

    with TestClient(orch_main.app) as client:
        r = client.post(
            "/runs/run_ap/approve",
            json={"action": "deep_search", "decision": "approved"},
        )
        assert r.status_code == 200
        assert r.json() == {"ok": True}


def test_whatif_proxies_to_verdict_service(
    monkeypatch: pytest.MonkeyPatch,
    fake_clients: Any,
    sample_profile: StudentProfile,
) -> None:
    _setup_test_manager(monkeypatch, fake_clients)
    with TestClient(orch_main.app) as client:
        resp = client.post(
            "/ideas/idea_1/whatif",
            json={
                "original_verdict": {
                    "idea_id": "idea_1",
                    "version": 1,
                    "run_id": "r1",
                    "verdict": "GO",
                    "stability": "BORDERLINE",
                    "score": 70.5,
                    "confidence": 0.8,
                    "gates": {"evidence": "pass", "feasibility": "pass", "risk": "pass", "duplicate": "pass"},
                    "weights": {},
                    "thresholds": {},
                    "scores": [],
                    "weakest_dimension": None,
                    "what_would_make_go": [],
                    "sensitivity": {"runs": 14, "flipped": 1},
                    "versions": {"engine": "m11@v1", "rubrics": "r5", "profile_weights": "w2"},
                },
                "change": {"dimension": "competition", "new_score": 3.0},
                "profile": sample_profile.model_dump(mode="json"),
            },
        )
        assert resp.status_code == 200
        assert resp.json()["version"] == 2


def test_challenge_proxies_to_critic(
    monkeypatch: pytest.MonkeyPatch,
    fake_clients: Any,
) -> None:
    _setup_test_manager(monkeypatch, fake_clients)
    with TestClient(orch_main.app) as client:
        resp = client.post(
            "/ideas/idea_1/challenge",
            json={
                "claim_text": "Export is slow",
                "evidence_ids": ["card_0#c0"],
                "evidence_pool": fake_clients.search_items[:1],
            },
        )
        assert resp.status_code == 200
        assert resp.json()["overall_supported"] is True


def test_health_ok(monkeypatch: pytest.MonkeyPatch, fake_clients: Any) -> None:
    _setup_test_manager(monkeypatch, fake_clients)
    with TestClient(orch_main.app) as client:
        assert client.get("/health").json() == {"status": "ok"}


def test_ready_checks_deps(monkeypatch: pytest.MonkeyPatch, fake_clients: Any) -> None:
    _setup_test_manager(monkeypatch, fake_clients)
    with TestClient(orch_main.app) as client:
        # In unit test without live Redis/Postgres/AgentOps, /ready returns 503 with checks dict
        resp = client.get("/ready")
        assert resp.status_code == 503
        assert "checks" in resp.json()


def test_metrics_prometheus_format(
    monkeypatch: pytest.MonkeyPatch, fake_clients: Any
) -> None:
    _setup_test_manager(monkeypatch, fake_clients)
    with TestClient(orch_main.app) as client:
        resp = client.get("/metrics")
        assert resp.status_code == 200
        assert "orchestrator_runs_total" in resp.text
        assert "orchestrator_active_runs" in resp.text
