"""Unit and integration tests for M9 Validation Agents (all LLM calls mocked)."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile
from services.validators.src.feature_extraction import compute_features
from services.validators.src.llm_adapter import (
    FallbackLLMClient,
    OllamaClient,
    get_client,
)
from services.validators.src.main import app
from services.validators.src.orchestrator import CANONICAL_DIMENSIONS, run_all_scorers
from services.validators.src.scorer import AbstainException, Scorer

RUBRIC_DIR = _REPO_ROOT / "rubrics"


def _make_profile() -> StudentProfile:
    return StudentProfile(
        user_id="stu_1",
        skills=["python", "fastapi", "react"],
        hours_per_week=15,
        weeks_available=12,
        team_size=2,
        compute="laptop",
        goal="portfolio",
        interests=["devtools", "edtech"],
    )


def _make_evidence() -> list[EvidenceItem]:
    return [
        EvidenceItem(
            evidence_id="card_hn_1#c0",
            card_id="card_hn_1",
            quote="Exporting reports is slow and frustrating in existing tools.",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=1",
            retrieved_at=date(2026, 11, 20),
        ),
        EvidenceItem(
            evidence_id="card_gh_2#c0",
            card_id="card_gh_2",
            quote="We need offline mode and GDPR privacy guarantees for python devtools.",
            source="github",
            url="https://github.com/org/repo/issues/1",
            retrieved_at=date(2026, 11, 21),
        ),
        EvidenceItem(
            evidence_id="card_gh_2#c1",
            card_id="card_gh_2",
            quote="Missing deterministic rubric export.",
            source="github",
            url="https://github.com/org/repo/issues/1",
            retrieved_at=date(2026, 11, 21),
        ),
    ]


def _mock_llm(return_value: dict[str, Any] | list[Any]) -> AsyncMock:
    llm = AsyncMock()
    llm.model = "mock-llama3.2:3b"
    if isinstance(return_value, list):
        llm.complete = AsyncMock(side_effect=return_value)
    else:
        llm.complete = AsyncMock(return_value=return_value)
    return llm


@pytest.mark.asyncio
async def test_demand_pain_scorer_valid_output() -> None:
    llm = _mock_llm(
        {
            "score": 4.0,
            "confidence": 0.85,
            "evidence_ids": ["card_hn_1#c0", "card_gh_2#c0"],
            "reason": "Repeated complaints across 2 platforms.",
        }
    )
    scorer = Scorer(["demand_pain"], RUBRIC_DIR, llm)
    scores = await scorer.score("Offline grader", _make_profile(), _make_evidence())

    assert len(scores) == 1
    assert scores[0].dimension == "demand_pain"
    assert scores[0].score == 4.0
    assert scores[0].confidence == 0.85
    assert scores[0].rubric_version == "demand_pain@v3"
    assert scores[0].model == "mock-llama3.2:3b"


@pytest.mark.asyncio
async def test_scorer_retries_once_on_invalid_json() -> None:
    llm = _mock_llm(
        [
            ValueError("Expecting value: line 1 column 1"),
            {
                "score": 3.5,
                "confidence": 0.8,
                "evidence_ids": ["card_hn_1#c0"],
                "reason": "Valid on retry.",
            },
        ]
    )
    scorer = Scorer(["demand_pain"], RUBRIC_DIR, llm)
    scores = await scorer.score("Offline grader", _make_profile(), _make_evidence())

    assert len(scores) == 1
    assert scores[0].score == 3.5
    assert llm.complete.call_count == 2


@pytest.mark.asyncio
async def test_scorer_abstains_after_two_invalid() -> None:
    llm = _mock_llm(
        [
            ValueError("bad json 1"),
            ValueError("bad json 2"),
        ]
    )
    scorer = Scorer(["demand_pain"], RUBRIC_DIR, llm)
    with pytest.raises(AbstainException):
        await scorer.score("Offline grader", _make_profile(), _make_evidence())
    assert llm.complete.call_count == 2


@pytest.mark.asyncio
async def test_scorer_rejects_fabricated_evidence_id() -> None:
    bad_payload = {
        "score": 4.0,
        "confidence": 0.9,
        "evidence_ids": ["fabricated_id#c99"],
        "reason": "Invented citation.",
    }
    llm = _mock_llm([bad_payload, bad_payload])
    scorer = Scorer(["demand_pain"], RUBRIC_DIR, llm)
    with pytest.raises(AbstainException, match="Fabricated evidence_ids"):
        await scorer.score("Offline grader", _make_profile(), _make_evidence())
    assert llm.complete.call_count == 2


@pytest.mark.asyncio
async def test_scorer_rejects_score_above_5() -> None:
    bad_payload = {
        "score": 5.8,
        "confidence": 0.9,
        "evidence_ids": ["card_hn_1#c0"],
        "reason": "Out of range.",
    }
    llm = _mock_llm([bad_payload, bad_payload])
    scorer = Scorer(["demand_pain"], RUBRIC_DIR, llm)
    with pytest.raises(AbstainException, match="out of range"):
        await scorer.score("Offline grader", _make_profile(), _make_evidence())
    assert llm.complete.call_count == 2


@pytest.mark.asyncio
async def test_competition_scorer_returns_two_dimensions() -> None:
    llm = _mock_llm(
        {
            "score": 3.5,
            "confidence": 0.8,
            "evidence_ids": ["card_hn_1#c0"],
            "reason": "Clear room to enter.",
        }
    )
    scorer = Scorer(["competition", "differentiation"], RUBRIC_DIR, llm)
    scores = await scorer.score("Offline grader", _make_profile(), _make_evidence())
    assert [s.dimension for s in scores] == ["competition", "differentiation"]


@pytest.mark.asyncio
async def test_feasibility_scorer_returns_feasibility_and_learning() -> None:
    llm = _mock_llm(
        {
            "score": 4.2,
            "confidence": 0.9,
            "evidence_ids": ["card_gh_2#c0"],
            "reason": "Matches skills and timeline.",
        }
    )
    scorer = Scorer(["feasibility", "learning"], RUBRIC_DIR, llm)
    scores = await scorer.score("Offline grader", _make_profile(), _make_evidence())
    assert [s.dimension for s in scores] == ["feasibility", "learning"]


@pytest.mark.asyncio
async def test_all_six_dimensions_returned() -> None:
    llm = _mock_llm(
        {
            "score": 3.8,
            "confidence": 0.85,
            "evidence_ids": ["card_hn_1#c0"],
            "reason": "Solid evidence.",
        }
    )
    scores = await run_all_scorers(
        "Offline grader", _make_profile(), _make_evidence(), llm=llm, rubric_dir=RUBRIC_DIR
    )
    assert tuple(s.dimension for s in scores) == CANONICAL_DIMENSIONS


@pytest.mark.asyncio
async def test_abstains_when_no_evidence() -> None:
    llm = _mock_llm({"score": 3.0, "confidence": 0.8, "evidence_ids": ["x"], "reason": "r"})
    scores = await run_all_scorers(
        "Offline grader", _make_profile(), [], llm=llm, rubric_dir=RUBRIC_DIR
    )
    assert scores == []
    llm.complete.assert_not_called()


def test_feature_extraction_n_sources() -> None:
    ev = _make_evidence()
    # 5 items across 2 card_ids and 2 sources
    extra_ev = ev + [
        EvidenceItem(
            evidence_id="card_hn_1#c1",
            card_id="card_hn_1",
            quote="Another quote from hn_1",
            source="hackernews",
            url="https://news.ycombinator.com/item?id=1",
            retrieved_at=date(2026, 11, 20),
        ),
        EvidenceItem(
            evidence_id="card_gh_2#c2",
            card_id="card_gh_2",
            quote="Another quote from gh_2",
            source="github",
            url="https://github.com/org/repo/issues/1",
            retrieved_at=date(2026, 11, 21),
        ),
    ]
    feats = compute_features(extra_ev, _make_profile(), "competition")
    assert feats["n_quotes"] == 5
    assert feats["n_sources"] == 2
    assert feats["n_platforms"] == 2


def test_feature_extraction_complaint_count() -> None:
    feats = compute_features(_make_evidence(), _make_profile(), "demand_pain")
    # card_hn_1#c0 ("slow", "frustrat"), card_gh_2#c0 ("need"), card_gh_2#c1 ("missing") -> 3
    assert feats["complaint_count"] == 3


def test_feature_extraction_risk_legal_mention() -> None:
    feats = compute_features(_make_evidence(), _make_profile(), "risk")
    assert feats["has_legal_mention"] is True
    assert feats["has_safety_mention"] is False


def test_feature_extraction_feasibility_effort() -> None:
    # Profile has 3 skills (penalty=0), laptop without ml/ai (penalty=0), team_size=2 -> 80 / (2**0.7) = 49.2
    feats = compute_features(_make_evidence(), _make_profile(), "feasibility")
    expected = round(80.0 / (2 ** 0.7), 1)
    assert feats["estimated_effort_hours"] == expected


def test_all_rubrics_load_and_validate() -> None:
    for dim in CANONICAL_DIMENSIONS:
        path = RUBRIC_DIR / f"{dim}.yaml"
        assert path.is_file(), f"Missing rubric {path}"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data["dimension"] == dim
        assert set(data["anchors"].keys()) == {0, 1, 2, 3, 4, 5}
        assert len(data["examples"]) >= 2


def test_llm_adapter_uses_ollama_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SCORER_FALLBACK_MODEL", raising=False)
    client = get_client()
    assert isinstance(client, OllamaClient)


@pytest.mark.asyncio
async def test_llm_adapter_falls_back_on_ollama_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("SCORER_FALLBACK_MODEL", "groq/llama-3.1-70b")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    client = get_client()
    assert isinstance(client, FallbackLLMClient)

    async def _fake_post(self: httpx.AsyncClient, url: str, **_kwargs: Any) -> httpx.Response:
        if "/api/chat" in url:
            raise httpx.ConnectError("Ollama down")
        return httpx.Response(
            status_code=200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "score": 4.0,
                                    "confidence": 0.8,
                                    "evidence_ids": ["card_hn_1#c0"],
                                    "reason": "Fallback succeeded",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 25},
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)
    result = await client.complete("sys", "usr", {}, dimension="demand_pain")
    assert result["score"] == 4.0

    captured = capsys.readouterr().out.strip().splitlines()
    log_records = [json.loads(line) for line in captured]
    assert any(rec.get("fallback_used") is True and rec.get("error") is None for rec in log_records)


def test_score_endpoint_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_llm = _mock_llm(
        {
            "score": 4.0,
            "confidence": 0.85,
            "evidence_ids": ["card_hn_1#c0"],
            "reason": "Strong evidence",
        }
    )
    monkeypatch.setattr("services.validators.src.main.get_llm_client", lambda: mock_llm)

    with TestClient(app) as test_client:
        resp = test_client.post(
            "/score",
            json={
                "idea_text": "Offline lab rubric grader",
                "profile": _make_profile().model_dump(mode="json"),
                "evidence": [e.model_dump(mode="json") for e in _make_evidence()],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["scores"]) == 6
        assert body["abstains"] == []
        assert isinstance(body["elapsed_ms"], int)

        assert test_client.get("/health").json() == {"status": "ok"}
        metrics = test_client.get("/metrics")
        assert metrics.status_code == 200
        assert "scorer_requests_total" in metrics.text
        assert "scorer_latency_seconds" in metrics.text

        # /ready returns 503 when Ollama is unreachable
        async def _fail_get(self: httpx.AsyncClient, url: str, **_kwargs: Any) -> httpx.Response:
            raise httpx.ConnectError("Ollama offline")

        monkeypatch.setattr(httpx.AsyncClient, "get", _fail_get)
        ready_resp = test_client.get("/ready")
        assert ready_resp.status_code == 503


@pytest.mark.asyncio
async def test_2dim_scorer_runs_dimensions_in_parallel() -> None:
    import asyncio
    import time

    call_times: list[float] = []

    class _SlowParallelMockLLM:
        model = "mock-parallel"

        async def complete(
            self,
            system: str,
            user: str,
            json_schema: dict[str, Any],
            *,
            dimension: str = "unknown",
        ) -> dict[str, Any]:
            _ = (system, user, json_schema, dimension)
            call_times.append(time.perf_counter())
            await asyncio.sleep(0.15)
            return {
                "score": 3.5,
                "confidence": 0.8,
                "evidence_ids": ["card_hn_1#c0"],
                "reason": "Parallel call succeeded.",
            }

    scorer = Scorer(["competition", "differentiation"], RUBRIC_DIR, _SlowParallelMockLLM())
    start = time.perf_counter()
    scores = await asyncio.wait_for(
        scorer.score("Offline grader", _make_profile(), _make_evidence()),
        timeout=0.25,
    )
    elapsed = time.perf_counter() - start
    assert len(scores) == 2
    assert len(call_times) == 2
    assert abs(call_times[1] - call_times[0]) < 0.05
    assert elapsed < 0.25


@pytest.mark.asyncio
async def test_abstain_reason_is_populated_on_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _timeout_post(
        self: httpx.AsyncClient, url: str, **_kwargs: Any
    ) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx.AsyncClient, "post", _timeout_post)
    client = OllamaClient(timeout_seconds=240.0)
    scorer = Scorer(["competition", "differentiation"], RUBRIC_DIR, client)
    scores = await scorer.score("Offline grader", _make_profile(), _make_evidence())

    assert scores == []
    assert len(scorer.abstains) == 2
    assert all("timeout" in item["reason"].lower() for item in scorer.abstains)


@pytest.mark.asyncio
async def test_abstain_reason_is_populated_on_invalid_json() -> None:
    llm = _mock_llm(
        [
            ValueError("bad json 1"),
            ValueError("bad json 2"),
            ValueError("bad json 3"),
            ValueError("bad json 4"),
        ]
    )
    scorer = Scorer(["competition", "differentiation"], RUBRIC_DIR, llm)
    scores = await scorer.score("Offline grader", _make_profile(), _make_evidence())

    assert scores == []
    assert len(scorer.abstains) == 2
    assert all("invalid JSON" in item["reason"] for item in scorer.abstains)


@pytest.mark.asyncio
async def test_max_evidence_per_prompt() -> None:
    captured_prompts: list[str] = []

    class _CaptureLLM:
        model = "mock-capture"

        async def complete(
            self,
            system: str,
            user: str,
            json_schema: dict[str, Any],
            *,
            dimension: str = "unknown",
        ) -> dict[str, Any]:
            _ = (system, json_schema, dimension)
            captured_prompts.append(user)
            return {
                "score": 4.0,
                "confidence": 0.9,
                "evidence_ids": ["card_19#c0"],
                "reason": "Top evidence cited.",
            }

    many_evidence = [
        EvidenceItem(
            evidence_id=f"card_{i}#c0",
            card_id=f"card_{i}",
            quote=f"Quote number {i} " + ("x" * (i * 5)),
            source="hackernews" if i % 2 == 0 else "github",
            url=f"https://example.com/{i}",
            retrieved_at=date(2026, 11, 20),
        )
        for i in range(20)
    ]
    scorer = Scorer(["demand_pain"], RUBRIC_DIR, _CaptureLLM())
    await scorer.score("Offline grader", _make_profile(), many_evidence)

    assert len(captured_prompts) == 1
    ev_section = captured_prompts[0].split("EVIDENCE (cite by evidence_id):\n")[1]
    ev_lines = [line for line in ev_section.splitlines() if line.startswith("[card_")]
    assert len(ev_lines) == 5


def test_system_prompt_has_reasoning_example() -> None:
    from services.validators.src.scorer import _SYSTEM_PROMPT

    assert "Good reason:" in _SYSTEM_PROMPT
    assert "Bad reason:" in _SYSTEM_PROMPT


def test_score_endpoint_returns_complete_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_llm = _mock_llm(
        {
            "score": 4.0,
            "confidence": 0.85,
            "evidence_ids": ["card_hn_1#c0"],
            "reason": "Strong evidence",
        }
    )
    monkeypatch.setattr("services.validators.src.main.get_llm_client", lambda: mock_llm)

    with TestClient(app) as test_client:
        resp = test_client.post(
            "/score",
            json={
                "idea_text": "Offline lab rubric grader",
                "profile": _make_profile().model_dump(mode="json"),
                "evidence": [e.model_dump(mode="json") for e in _make_evidence()],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["complete"] is True

        # With empty evidence, complete must be False and abstains must have reasons
        resp_empty = test_client.post(
            "/score",
            json={
                "idea_text": "Offline lab rubric grader",
                "profile": _make_profile().model_dump(mode="json"),
                "evidence": [],
            },
        )
        assert resp_empty.status_code == 200
        body_empty = resp_empty.json()
        assert body_empty["complete"] is False
        assert len(body_empty["abstains"]) == 6
        assert all(a["reason"] for a in body_empty["abstains"])
