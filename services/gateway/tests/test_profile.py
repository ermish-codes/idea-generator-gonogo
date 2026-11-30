"""Tests for GET /profile and PUT /profile endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _register_and_get_headers(client: TestClient, email: str = "prof@example.com") -> dict[str, str]:
    resp = client.post(
        "/auth/register",
        json={"email": email, "password": "password123"},
    )
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _profile_payload(goal: str = "portfolio") -> dict[str, object]:
    return {
        "skills": ["python", "fastapi"],
        "hours_per_week": 15,
        "weeks_available": 12,
        "team_size": 2,
        "compute": "laptop",
        "goal": goal,
        "interests": ["devtools", "edtech"],
    }


def test_get_profile_401_without_token(client: TestClient) -> None:
    resp = client.get("/profile")
    assert resp.status_code == 401


def test_put_profile_creates_and_increments_version(client: TestClient) -> None:
    headers = _register_and_get_headers(client)

    # Initially 404 before profile is set
    assert client.get("/profile", headers=headers).status_code == 404

    r1 = client.put("/profile", json=_profile_payload("portfolio"), headers=headers)
    assert r1.status_code == 200
    assert r1.json()["version"] == 1
    assert r1.json()["goal"] == "portfolio"

    r2 = client.put("/profile", json=_profile_payload("startup"), headers=headers)
    assert r2.status_code == 200
    assert r2.json()["version"] == 2
    assert r2.json()["goal"] == "startup"

    r_get = client.get("/profile", headers=headers)
    assert r_get.status_code == 200
    assert r_get.json()["version"] == 2


def test_put_profile_invalid_goal_returns_422(client: TestClient) -> None:
    headers = _register_and_get_headers(client, email="badgoal@example.com")
    resp = client.put("/profile", json=_profile_payload("world_domination"), headers=headers)
    assert resp.status_code == 422
