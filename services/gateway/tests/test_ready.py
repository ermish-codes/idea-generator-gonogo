"""Tests for /health, /ready, /metrics, and M1/M3 501 placeholder routes."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

from fastapi.testclient import TestClient

from services.gateway.src.db.session import get_session
from services.gateway.src.main import app


def test_health_returns_ok(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_ready_returns_200_and_metrics_exposed(client: TestClient) -> None:
    resp = client.get("/ready")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ready"}

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert "http_requests_total" in metrics_resp.text
    assert "http_request_duration_seconds" in metrics_resp.text


def test_ready_returns_503_when_db_down(client: TestClient) -> None:
    class _BrokenSession:
        async def execute(self, *_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError("Postgres connection refused")

    async def _broken_get_session() -> AsyncGenerator[Any, None]:
        yield _BrokenSession()

    app.dependency_overrides[get_session] = _broken_get_session
    resp = client.get("/ready")
    assert resp.status_code == 503
    assert resp.json() == {"status": "unavailable"}


def test_placeholder_routes_return_501(client: TestClient) -> None:
    assert client.post("/discover").status_code == 501
    assert client.post("/validate").status_code == 501
    assert client.get("/runs/run_1").status_code == 501
    assert client.get("/runs/run_1/events").status_code == 501
    assert client.post("/runs/run_1/answer").status_code == 501
    assert client.post("/runs/run_1/approve").status_code == 501
    assert client.post("/ideas/idea_1/challenge").status_code == 501
    assert client.post("/ideas/idea_1/whatif").status_code == 501
    assert client.get("/ideas").status_code == 501
    assert client.get("/ideas/idea_1/versions").status_code == 501
    assert client.get("/compare").status_code == 501
