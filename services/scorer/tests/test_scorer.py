"""Unit tests for M10 Scoring Model: abstain, valid score, retry on bad JSON/ID, hosted fallback."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from services.scorer.src.main import ModelBackend, app, state
from services.scorer.src.prompting import parse_and_validate_score
from services.scorer.src.rubric_loader import list_available_rubrics, load_rubric


def _base_payload(with_evidence: bool = True) -> dict:
    evidence = (
        [
            {
                "evidence_id": "card_hn01#c0",
                "card_id": "card_hn01",
                "quote": "Teams waste hours triaging flaky Playwright CI runs.",
                "source": "hackernews",
                "url": "https://news.ycombinator.com/item?id=1",
                "retrieved_at": date.today().isoformat(),
            }
        ]
        if with_evidence
        else []
    )
    return {
        "dimension": "demand_pain",
        "idea_text": "Automated flaky CI test triager",
        "evidence": evidence,
        "profile": {
            "user_id": "u_1",
            "skills": ["python"],
            "hours_per_week": 12,
            "weeks_available": 10,
            "team_size": 2,
            "compute": "laptop",
            "goal": "portfolio",
            "interests": ["devtools"],
        },
        "features": {"n_sources": 4},
    }


def test_abstain_without_evidence() -> None:
    client = TestClient(app)
    resp = client.post("/score", json=_base_payload(with_evidence=False))
    assert resp.status_code == 200
    assert resp.json()["abstain"] is True


def test_retry_once_then_succeed_on_local_model() -> None:
    attempts = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            # Invalid JSON on first try
            return httpx.Response(200, json={"message": {"content": "NOT JSON"}})
        # Valid JSON on retry
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "score": 4.0,
                            "confidence": 0.85,
                            "evidence_ids": ["card_hn01#c0"],
                            "reason": "Cites [card_hn01#c0] showing CI flake pain.",
                        }
                    )
                }
            },
        )

    state.backend = ModelBackend(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    client = TestClient(app)
    resp = client.post("/score", json=_base_payload())
    assert resp.status_code == 200
    body = resp.json()
    assert attempts["n"] == 2
    assert body["score"] == 4.0
    assert body["evidence_ids"] == ["card_hn01#c0"]


def test_fallback_to_hosted_after_hallucinated_evidence_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOSTED_LLM_API_KEY", "test-key")
    monkeypatch.setenv("HOSTED_LLM_BASE_URL", "https://hosted.example/v1")
    monkeypatch.setenv("HOSTED_LLM_MODEL", "llama-hosted")

    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        if "chat/completions" in str(req.url):
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "score": 3.5,
                                        "confidence": 0.8,
                                        "evidence_ids": ["card_hn01#c0"],
                                        "reason": "Hosted fallback cites [card_hn01#c0].",
                                    }
                                )
                            }
                        }
                    ]
                },
            )
        # Local model keeps hallucinating fake evidence ID
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "score": 5.0,
                            "confidence": 0.9,
                            "evidence_ids": ["card_fake99#c0"],
                            "reason": "Hallucinated card.",
                        }
                    )
                }
            },
        )

    state.backend = ModelBackend(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    client = TestClient(app)
    resp = client.post("/score", json=_base_payload())
    assert resp.status_code == 200
    body = resp.json()
    assert len(calls) == 3  # 2 local attempts + 1 hosted fallback
    assert body["model"] == "hosted:llama-hosted"
    assert body["evidence_ids"] == ["card_hn01#c0"]

    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json()["status"] == "ready"
    assert "scorer_fallbacks_total" in client.get("/metrics").text


def test_all_six_official_rubrics_load() -> None:
    dims = list_available_rubrics()
    for required in ("demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"):
        assert required in dims
        spec = load_rubric(required)
        assert set(spec.anchors.keys()) == {0, 1, 2, 3, 4, 5}
        assert spec.rubric_version.startswith(f"{required}@v")


def test_openai_compat_backend_and_double_failure_abstain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCORER_BACKEND", "openai_compat")
    monkeypatch.setenv("LOCAL_MODEL_URL", "http://local-vllm:8080/v1")
    monkeypatch.setenv("SCORER_MODEL_NAME", "scorer-q4")

    def compat_ok(req: httpx.Request) -> httpx.Response:
        assert "/v1/chat/completions" in str(req.url)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "score": 3.0,
                                    "confidence": 0.78,
                                    "evidence_ids": ["card_hn01#c0"],
                                    "reason": "OpenAI-compat response citing [card_hn01#c0].",
                                }
                            )
                        }
                    }
                ]
            },
        )

    state.backend = ModelBackend(http_client=httpx.AsyncClient(transport=httpx.MockTransport(compat_ok)))
    client = TestClient(app)
    ok_resp = client.post("/score", json=_base_payload())
    assert ok_resp.status_code == 200
    assert ok_resp.json()["model"] == "scorer-q4"

    # Both local and hosted fail -> returns clean abstain=True (never crashes 500)
    monkeypatch.setenv("HOSTED_LLM_API_KEY", "")

    def all_fail(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="backend unavailable")

    state.backend = ModelBackend(http_client=httpx.AsyncClient(transport=httpx.MockTransport(all_fail)))
    ab_resp = client.post("/score", json=_base_payload())
    assert ab_resp.status_code == 200
    assert ab_resp.json()["abstain"] is True
    assert "failed validation" in ab_resp.json()["reason"].lower()


def test_mixed_valid_and_invalid_evidence_ids_rejected() -> None:
    raw_mixed = json.dumps(
        {
            "score": 4.0,
            "confidence": 0.9,
            "evidence_ids": ["card_hn01#c0", "card_fake99#c0"],
            "reason": "Mixed valid and fake IDs.",
        }
    )
    with pytest.raises(ValueError, match="disallowed evidence_ids"):
        parse_and_validate_score(
            raw_text=raw_mixed,
            dimension="demand_pain",
            allowed_evidence_ids={"card_hn01#c0"},
            rubric_version="demand_pain@v3",
            model_name="test",
        )

    raw_empty = json.dumps(
        {
            "score": 3.0,
            "confidence": 0.7,
            "evidence_ids": [],
            "reason": "Empty IDs.",
        }
    )
    with pytest.raises(ValueError, match="non-empty evidence_ids"):
        parse_and_validate_score(
            raw_text=raw_empty,
            dimension="demand_pain",
            allowed_evidence_ids={"card_hn01#c0"},
            rubric_version="demand_pain@v3",
            model_name="test",
        )


def test_endpoint_rejects_mixed_ids_and_triggers_retry() -> None:
    attempts = {"n": 0}

    def handler(_req: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            # Mixes 1 valid ID with 1 disallowed ID -> must reject and retry
            return httpx.Response(
                200,
                json={
                    "message": {
                        "content": json.dumps(
                            {
                                "score": 4.0,
                                "confidence": 0.85,
                                "evidence_ids": ["card_hn01#c0", "fabricated#c0"],
                                "reason": "Mixed citation.",
                            }
                        )
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "score": 4.0,
                            "confidence": 0.85,
                            "evidence_ids": ["card_hn01#c0"],
                            "reason": "Clean retry citing only [card_hn01#c0].",
                        }
                    )
                }
            },
        )

    state.backend = ModelBackend(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    client = TestClient(app)
    resp = client.post("/score", json=_base_payload())
    assert resp.status_code == 200
    assert attempts["n"] == 2
    assert resp.json()["evidence_ids"] == ["card_hn01#c0"]
