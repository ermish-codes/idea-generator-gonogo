"""Tests for /validate, /discover, and /runs/* gateway proxy routes."""

from __future__ import annotations

import fakeredis.aioredis
import httpx
import respx
from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, email: str = "runs@example.com") -> tuple[dict[str, str], str]:
    resp = client.post(
        "/auth/register",
        json={"email": email, "password": "password123"},
    )
    data = resp.json()
    return {"Authorization": f"Bearer {data['token']}"}, str(data["user_id"])


def _set_profile(client: TestClient, headers: dict[str, str]) -> None:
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


def test_validate_requires_auth(client: TestClient) -> None:
    resp = client.post("/validate", json={"idea_text": "Offline grader"})
    assert resp.status_code == 401


@respx.mock
def test_validate_loads_profile_if_omitted(client: TestClient) -> None:
    headers, _ = _auth_headers(client, "loadprof@example.com")
    _set_profile(client, headers)

    route = respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_abc123"})
    )
    resp = client.post("/validate", headers=headers, json={"idea_text": "Offline grader"})
    assert resp.status_code == 202
    assert route.called
    assert resp.json()["run_id"] == "run_abc123"


def test_validate_404_if_no_profile(client: TestClient) -> None:
    headers, _ = _auth_headers(client, "noprof@example.com")
    resp = client.post("/validate", headers=headers, json={"idea_text": "Offline grader"})
    assert resp.status_code == 404


@respx.mock
def test_validate_rate_limit_blocks_4th_call_in_10min(client: TestClient) -> None:
    headers, _ = _auth_headers(client, "rl4@example.com")
    _set_profile(client, headers)

    respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_rl"})
    )
    for _ in range(3):
        r = client.post("/validate", headers=headers, json={"idea_text": "Idea"})
        assert r.status_code == 202
    r4 = client.post("/validate", headers=headers, json={"idea_text": "Idea"})
    assert r4.status_code == 429


@respx.mock
def test_validate_proxies_to_orchestrator(client: TestClient) -> None:
    headers, _ = _auth_headers(client, "proxy@example.com")
    _set_profile(client, headers)

    route = respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_p1"})
    )
    resp = client.post("/validate", headers=headers, json={"idea_text": "Offline grader"})
    assert resp.status_code == 202
    assert route.called
    assert resp.json() == {"run_id": "run_p1", "events_url": "/runs/run_p1/events"}


@respx.mock
def test_validate_stores_run_ownership_in_redis(
    client: TestClient, fake_redis: fakeredis.aioredis.FakeRedis
) -> None:
    import asyncio

    headers, user_id = _auth_headers(client, "owner@example.com")
    _set_profile(client, headers)
    respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_own_1"})
    )
    resp = client.post("/validate", headers=headers, json={"idea_text": "Idea"})
    assert resp.status_code == 202
    stored = asyncio.run(fake_redis.get("run_owner:run_own_1"))
    assert stored == user_id


@respx.mock
def test_get_run_forbidden_for_other_users_run(client: TestClient) -> None:
    h1, _ = _auth_headers(client, "u1@example.com")
    h2, _ = _auth_headers(client, "u2@example.com")
    _set_profile(client, h1)

    respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_u1"})
    )
    client.post("/validate", headers=h1, json={"idea_text": "Idea"})

    resp = client.get("/runs/run_u1", headers=h2)
    assert resp.status_code == 403


@respx.mock
def test_get_run_proxies_and_returns_json(client: TestClient) -> None:
    headers, _ = _auth_headers(client, "getrun@example.com")
    _set_profile(client, headers)
    respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_gr"})
    )
    respx.get("http://localhost:8003/runs/run_gr").mock(
        return_value=httpx.Response(200, json={"run_id": "run_gr", "state": "completed"})
    )
    client.post("/validate", headers=headers, json={"idea_text": "Idea"})
    resp = client.get("/runs/run_gr", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["state"] == "completed"


@respx.mock
def test_events_streams_sse(client: TestClient) -> None:
    headers, _ = _auth_headers(client, "sse@example.com")
    _set_profile(client, headers)
    respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_sse"})
    )
    respx.get("http://localhost:8003/runs/run_sse/events").mock(
        return_value=httpx.Response(
            200,
            content=b"event: run_started\ndata: {\"type\":\"run_started\"}\n\n",
            headers={"Content-Type": "text/event-stream"},
        )
    )
    client.post("/validate", headers=headers, json={"idea_text": "Idea"})
    resp = client.get("/runs/run_sse/events", headers=headers)
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]
    assert "run_started" in resp.text


@respx.mock
def test_approve_proxies(client: TestClient) -> None:
    headers, _ = _auth_headers(client, "app@example.com")
    _set_profile(client, headers)
    respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_app"})
    )
    respx.post("http://localhost:8003/runs/run_app/approve").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )
    client.post("/validate", headers=headers, json={"idea_text": "Idea"})
    resp = client.post(
        "/runs/run_app/approve",
        headers=headers,
        json={"action": "deep_search", "decision": "approved"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


@respx.mock
def test_list_runs_filters_by_ownership(client: TestClient) -> None:
    headers, _ = _auth_headers(client, "list@example.com")
    _set_profile(client, headers)
    respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_mine"})
    )
    respx.get("http://localhost:8003/runs").mock(
        return_value=httpx.Response(
            200,
            json={
                "runs": [
                    {"run_id": "run_mine", "state": "completed"},
                    {"run_id": "run_other", "state": "completed"},
                ]
            },
        )
    )
    client.post("/validate", headers=headers, json={"idea_text": "Idea"})
    resp = client.get("/runs", headers=headers)
    assert resp.status_code == 200
    assert [r["run_id"] for r in resp.json()["runs"]] == ["run_mine"]


@respx.mock
def test_sse_events_accepts_token_query_param(client: TestClient) -> None:
    headers, _ = _auth_headers(client, "sse_q@example.com")
    token = headers["Authorization"].split(" ", 1)[1]
    _set_profile(client, headers)

    respx.post("http://localhost:8003/validate").mock(
        return_value=httpx.Response(202, json={"run_id": "run_sse_q"})
    )
    respx.get("http://localhost:8003/runs/run_sse_q/events").mock(
        return_value=httpx.Response(
            200,
            content=b'event: run_completed\ndata: {"type":"run_completed"}\n\n',
            headers={"content-type": "text/event-stream"},
        )
    )
    client.post("/validate", headers=headers, json={"idea_text": "SSE Idea"})

    resp = client.get(f"/runs/run_sse_q/events?token={token}")
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]
    assert "run_completed" in resp.text

    bad_resp = client.get("/runs/run_sse_q/events?token=invalid-jwt")
    assert bad_resp.status_code == 401
