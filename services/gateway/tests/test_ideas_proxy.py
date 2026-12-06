"""Tests for /ideas/* and /compare gateway routes."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import fakeredis.aioredis
import httpx
import respx
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from services.gateway.src.db.models import Idea, IdeaVersion, VerdictRecord


def _register(client: TestClient, email: str) -> tuple[dict[str, str], uuid.UUID]:
    r = client.post("/auth/register", json={"email": email, "password": "password123"})
    d = r.json()
    return {"Authorization": f"Bearer {d['token']}"}, uuid.UUID(d["user_id"])


def _verdict_payload(idea_id: str, version: int, score: float, verdict: str = "GO") -> dict[str, Any]:
    return {
        "idea_id": str(idea_id),
        "version": version,
        "run_id": "run_1",
        "verdict": verdict,
        "stability": "STABLE",
        "score": score,
        "confidence": 0.85,
        "gates": {"evidence": "pass", "feasibility": "pass", "risk": "pass", "duplicate": "pass"},
        "weights": {"demand_pain": 15, "competition": 15, "differentiation": 15, "feasibility": 25, "risk": 10, "learning": 20},
        "thresholds": {"T_go": 70.0, "T_no": 50.0, "floor": 1.5},
        "scores": [
            {
                "dimension": d,
                "score": 4.0 if d != "competition" else 2.0,
                "confidence": 0.85,
                "evidence_ids": ["ev_1"],
                "features": {},
                "reason": "ok",
                "rubric_version": "r5",
                "model": "m",
            }
            for d in ("demand_pain", "competition", "differentiation", "feasibility", "risk", "learning")
        ],
        "weakest_dimension": None,
        "what_would_make_go": [],
        "sensitivity": {"runs": 14, "flipped": 0},
        "versions": {"engine": "m11@v1", "rubrics": "r5", "profile_weights": "w2"},
    }


def _seed_idea(
    sqlite_engine: Engine,
    user_id: uuid.UUID,
    title: str,
    versions: list[tuple[int, float, str]],
) -> uuid.UUID:
    idea_id = uuid.uuid4()
    with Session(sqlite_engine) as s:
        s.add(Idea(id=idea_id, user_id=user_id, title=title, source="own"))
        s.flush()
        for ver_num, score, verdict in versions:
            iv_id = uuid.uuid4()
            s.add(IdeaVersion(id=iv_id, idea_id=idea_id, version=ver_num, text=title))
            s.flush()
            s.add(
                VerdictRecord(
                    id=uuid.uuid4(),
                    version_id=iv_id,
                    run_id="run_seed",
                    verdict=verdict,
                    stability="STABLE",
                    score=score,
                    confidence=0.85,
                    payload=_verdict_payload(str(idea_id), ver_num, score, verdict),
                )
            )
        s.commit()
    return idea_id

def _sample_verdict(
    idea_id: str,
    version: int = 1,
    score: float = 70.0,
    verdict: str = "GO",
) -> dict:
    """Minimal Verdict-shaped dict for respx mocks in whatif/proxy tests."""
    return {
        "idea_id": str(idea_id),
        "version": version,
        "run_id": f"run_test_{version}",
        "verdict": verdict,
        "stability": "STABLE",
        "score": score,
        "confidence": 0.75,
        "gates": {
            "evidence": "pass",
            "feasibility": "pass",
            "risk": "pass",
            "duplicate": "pass",
        },
        "weights": {
            "demand_pain": 15,
            "competition": 15,
            "differentiation": 15,
            "feasibility": 25,
            "risk": 10,
            "learning": 20,
        },
        "thresholds": {"T_go": 70, "T_no": 50, "floor": 1.5},
        "scores": [],
        "weakest_dimension": None,
        "what_would_make_go": [],
        "sensitivity": {"runs": 14, "flipped": 0},
        "versions": {
            "engine": "m11@v1",
            "rubrics": "r5",
            "profile_weights": "w2",
        },
    }

@respx.mock
def test_challenge_proxies_to_m3(client: TestClient) -> None:
    headers, _ = _register(client, "chal@example.com")
    respx.post("http://localhost:8003/ideas/idea_1/challenge").mock(
        return_value=httpx.Response(200, json={"overall_supported": True, "results": []})
    )
    resp = client.post(
        "/ideas/idea_1/challenge",
        headers=headers,
        json={"claim_text": "Export is slow", "evidence_ids": ["ev_1"], "evidence_pool": []},
    )
    assert resp.status_code == 200
    assert resp.json()["overall_supported"] is True


@respx.mock
def test_whatif_saves_new_version_and_invalidates_cache(
    client: TestClient,
    sqlite_engine: Engine,
    fake_redis: fakeredis.aioredis.FakeRedis,
) -> None:
    headers, uid = _register(client, "wi@example.com")
    idea_id = _seed_idea(sqlite_engine, uid, "Offline Grader", [(1, 70.5, "GO")])
    cache_key = f"idea_validator:verdict:{idea_id}:pv1:rvr5:wvw2"
    asyncio.run(fake_redis.set(cache_key, '{"cached":true}'))

    updated_payload = _verdict_payload(str(idea_id), 2, 73.5, "GO")
    respx.post(f"http://localhost:8003/ideas/{idea_id}/whatif").mock(
        return_value=httpx.Response(200, json=updated_payload)
    )

    resp = client.post(
        f"/ideas/{idea_id}/whatif",
        headers=headers,
        json={
            "original_verdict": _verdict_payload(str(idea_id), 1, 70.5, "GO"),
            "change": {"dimension": "competition", "new_score": 3.0},
            "profile": {
                "user_id": str(uid),
                "skills": ["python"],
                "hours_per_week": 15,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["edtech"],
            },
        },
    )
    assert resp.status_code == 200
    assert resp.json()["version"] == 2
    assert asyncio.run(fake_redis.get(cache_key)) is None

    vers = client.get(f"/ideas/{idea_id}/versions", headers=headers)
    assert vers.status_code == 200
    assert len(vers.json()) == 2


def test_whatif_verifies_ownership(client: TestClient, sqlite_engine: Engine) -> None:
    _, uid1 = _register(client, "wi1@example.com")
    h2, uid2 = _register(client, "wi2@example.com")
    idea_id = _seed_idea(sqlite_engine, uid1, "Owner1 Idea", [(1, 70.5, "GO")])

    resp = client.post(
        f"/ideas/{idea_id}/whatif",
        headers=h2,
        json={
            "original_verdict": _verdict_payload(str(idea_id), 1, 70.5, "GO"),
            "change": {"dimension": "competition", "new_score": 3.0},
            "profile": {
                "user_id": str(uid2),
                "skills": ["python"],
                "hours_per_week": 15,
                "weeks_available": 12,
                "team_size": 2,
                "compute": "laptop",
                "goal": "portfolio",
                "interests": ["edtech"],
            },
        },
    )
    assert resp.status_code == 403


def test_list_ideas_returns_latest_only(client: TestClient, sqlite_engine: Engine) -> None:
    headers, uid = _register(client, "listi@example.com")
    _seed_idea(sqlite_engine, uid, "Multi Version Idea", [(1, 65.0, "PIVOT"), (2, 74.0, "GO")])

    resp = client.get("/ideas", headers=headers)
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    assert items[0]["latest_verdict"] == "GO"
    assert items[0]["latest_score"] == 74.0
    assert items[0]["n_versions"] == 2


def test_compare_returns_deltas_and_winner(client: TestClient, sqlite_engine: Engine) -> None:
    headers, uid = _register(client, "cmp@example.com")
    id_a = _seed_idea(sqlite_engine, uid, "Idea A", [(1, 65.0, "PIVOT")])
    id_b = _seed_idea(sqlite_engine, uid, "Idea B", [(1, 80.0, "GO")])

    resp = client.get(f"/compare?a={id_a}&b={id_b}", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["winner"] == "b"
    assert body["deltas"]["demand_pain"] == 0.0


def test_compare_tie_when_close(client: TestClient, sqlite_engine: Engine) -> None:
    headers, uid = _register(client, "cmptie@example.com")
    id_a = _seed_idea(sqlite_engine, uid, "Idea A", [(1, 72.0, "GO")])
    id_b = _seed_idea(sqlite_engine, uid, "Idea B", [(1, 72.5, "GO")])

    resp = client.get(f"/compare?a={id_a}&b={id_b}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["winner"] == "tie"


@respx.mock
def test_challenge_ui_shorthand_loads_db_evidence(
    client: TestClient, sqlite_engine: Engine
) -> None:
    headers, uid = _register(client, "chal_ui@example.com")
    idea_id = _seed_idea(sqlite_engine, uid, "Challenged Idea", [(1, 70.0, "GO")])

    respx.post(f"http://localhost:8003/ideas/{idea_id}/challenge").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [{"verdict": "SUPPORTED", "reason": "Grounded in evidence."}],
                "overall_supported": True,
                "unknown_citations": [],
            },
        )
    )
    resp = client.post(
        f"/ideas/{idea_id}/challenge",
        headers=headers,
        json={"claim_text": "Strong demand"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["defended"] is True
    assert "Grounded in evidence" in body["reason"]


@respx.mock
def test_whatif_ui_shorthand_loads_db_verdict_and_profile(
    client: TestClient, sqlite_engine: Engine
) -> None:
    headers, uid = _register(client, "whatif_ui@example.com")
    idea_id = _seed_idea(sqlite_engine, uid, "WhatIf UI Idea", [(1, 68.0, "PIVOT")])
    client.put(
        "/profile",
        headers=headers,
        json={
            "skills": ["python"],
            "hours_per_week": 15,
            "weeks_available": 10,
            "team_size": 1,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["devtools"],
        },
    )
    v2 = _sample_verdict(idea_id, version=2, score=74.0, verdict="GO")
    respx.post(f"http://localhost:8003/ideas/{idea_id}/whatif").mock(
        return_value=httpx.Response(200, json=v2)
    )

    resp = client.post(
        f"/ideas/{idea_id}/whatif",
        headers=headers,
        json={"dimension": "competition", "new_score": 3.5},
    )
    assert resp.status_code == 200
    assert resp.json()["version"] == 2
    assert resp.json()["verdict"] == "GO"
