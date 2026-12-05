"""Tests for gateway Prometheus proxy and rate-limit metrics."""

from __future__ import annotations

import httpx
import respx
from fastapi.testclient import TestClient


@respx.mock
def test_new_metrics_present_in_prometheus_output(client: TestClient) -> None:
    r = client.post("/auth/register", json={"email": "met@example.com", "password": "password123"})
    token = r.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.put(
        "/profile",
        headers=headers,
        json={
            "skills": ["python"],
            "hours_per_week": 15,
            "weeks_available": 12,
            "team_size": 2,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["edtech"],
        },
    )
    respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_met"})
    )
    for _ in range(4):
        client.post("/validate", headers=headers, json={"idea_text": "Idea"})

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    text = metrics_resp.text
    assert "gateway_proxy_requests_total" in text
    assert "gateway_proxy_latency_seconds" in text
    assert "gateway_rate_limit_hits_total" in text
    assert "gateway_sse_active_connections" in text
