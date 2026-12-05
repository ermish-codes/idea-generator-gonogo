"""FastAPI service for M10 Scoring Model (fine-tuned 1B-3B model + retry + hosted fallback)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import httpx
import structlog
from fastapi import FastAPI, HTTPException, Response, status
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.dimension_score import Dimension, DimensionScore
from schemas.evidence import EvidenceItem
from schemas.profile import StudentProfile
from services._shared.metrics import safe_counter, safe_histogram
from services.scorer.src.prompting import (
    build_scoring_messages,
    parse_and_validate_score,
)
from services.scorer.src.rubric_loader import (
    RubricSpec,
    list_available_rubrics,
    load_rubric,
)

logger = structlog.get_logger("m10-scorer")

SCORER_REQUESTS_TOTAL = safe_counter(
    "scorer_requests_total",
    "Total M10 /score requests by dimension and outcome",
    ["dimension", "outcome"],
)
SCORER_ABSTAINS_TOTAL = safe_counter(
    "scorer_abstains_total",
    "Total abstentions due to missing evidence or failed validation",
    ["dimension"],
)
SCORER_RETRIES_TOTAL = safe_counter(
    "scorer_retries_total",
    "Total schema/evidence retries on primary model",
    ["dimension"],
)
SCORER_FALLBACKS_TOTAL = safe_counter(
    "scorer_fallbacks_total",
    "Total fallbacks from fine-tuned model to hosted model",
    ["dimension", "reason"],
)
SCORER_LATENCY_SECONDS = safe_histogram(
    "scorer_latency_seconds",
    "Latency of M10 /score calls in seconds",
    ["dimension"],
)


class ScoreRequest(BaseModel):
    dimension: Dimension
    idea_text: str = Field(min_length=1)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    profile: StudentProfile
    rubric_version: str | None = None
    features: dict[str, Any] = Field(default_factory=dict)


class AbstainResponse(BaseModel):
    abstain: bool = True
    reason: str


class ModelBackend:
    """Calls local fine-tuned model (Ollama / OpenAI-compatible llama.cpp) and hosted fallback."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._client = http_client

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def generate_local(self, messages: list[dict[str, str]]) -> tuple[str, str]:
        """Call fine-tuned 1B-3B model container (Ollama or llama.cpp OpenAI-compat)."""
        backend = os.getenv("SCORER_BACKEND", "ollama").lower()
        model_name = os.getenv("SCORER_MODEL_NAME", "scorer-lora@v1")
        client = self._get_client()

        if backend == "openai_compat":
            base = os.getenv("LOCAL_MODEL_URL", "http://localhost:8080/v1").rstrip("/")
            resp = await client.post(
                f"{base}/chat/completions",
                json={"model": model_name, "messages": messages, "temperature": 0.1},
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            return str(text), model_name

        # Default: Ollama `/api/chat`
        ollama_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        ollama_model = os.getenv("OLLAMA_MODEL", model_name)
        resp = await client.post(
            f"{ollama_url}/api/chat",
            json={
                "model": ollama_model,
                "messages": messages,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.1},
            },
        )
        resp.raise_for_status()
        data = resp.json()
        content = (data.get("message") or {}).get("content") or data.get("response") or ""
        return str(content), model_name

    async def generate_hosted(self, messages: list[dict[str, str]]) -> tuple[str, str]:
        """Fallback to hosted OpenAI-compatible endpoint (e.g. Groq / OpenAI / Gemini)."""
        api_key = os.getenv("HOSTED_LLM_API_KEY", "").strip()
        if not api_key or api_key == "replace-with-your-api-key":
            raise RuntimeError("HOSTED_LLM_API_KEY is not configured")

        base = os.getenv("HOSTED_LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
        hosted_model = os.getenv("HOSTED_LLM_MODEL", "llama-3.1-8b-instant")
        client = self._get_client()
        resp = await client.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": hosted_model, "messages": messages, "temperature": 0.1},
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return str(text), f"hosted:{hosted_model}"


class ScorerState:
    def __init__(self) -> None:
        self.backend = ModelBackend()


state = ScorerState()
app = FastAPI(title="M10 Scoring Model Service", version="1.0.0")


@app.post("/score")
async def score_idea(req: ScoreRequest) -> JSONResponse:
    """Score an idea on one dimension using its versioned rubric, retrying once then falling back."""
    if not req.evidence:
        SCORER_ABSTAINS_TOTAL.labels(dimension=req.dimension).inc()
        SCORER_REQUESTS_TOTAL.labels(dimension=req.dimension, outcome="abstain_no_evidence").inc()
        return JSONResponse(
            content=AbstainResponse(
                abstain=True,
                reason="No evidence items provided; scorer abstains per rubric policy.",
            ).model_dump()
        )

    try:
        rubric: RubricSpec = load_rubric(req.dimension)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    rubric_ver = req.rubric_version or rubric.rubric_version
    allowed_ids = {item.evidence_id for item in req.evidence}
    messages = build_scoring_messages(
        dimension=req.dimension,
        idea_text=req.idea_text,
        evidence=req.evidence,
        profile=req.profile,
        rubric=rubric,
        features=req.features,
    )

    with SCORER_LATENCY_SECONDS.labels(dimension=req.dimension).time():
        last_err = ""
        # Attempt 1 + Retry 1 on local fine-tuned model
        for attempt in range(2):
            try:
                raw, model_name = await state.backend.generate_local(messages)
                validated: DimensionScore = parse_and_validate_score(
                    raw_text=raw,
                    dimension=req.dimension,
                    allowed_evidence_ids=allowed_ids,
                    rubric_version=rubric_ver,
                    model_name=model_name,
                    features=req.features,
                )
                SCORER_REQUESTS_TOTAL.labels(dimension=req.dimension, outcome="local_ok").inc()
                return JSONResponse(content=validated.model_dump(mode="json"))
            except (httpx.HTTPError, RuntimeError, ValueError, TypeError, KeyError) as exc:
                last_err = str(exc)
                if attempt == 0:
                    SCORER_RETRIES_TOTAL.labels(dimension=req.dimension).inc()
                    messages = build_scoring_messages(
                        dimension=req.dimension,
                        idea_text=req.idea_text,
                        evidence=req.evidence,
                        profile=req.profile,
                        rubric=rubric,
                        features=req.features,
                        retry_reason=last_err,
                    )

        # Fallback to hosted model
        fallback_reason = "invalid_output" if "JSON" in last_err or "Schema" in last_err or "evidence" in last_err else "local_unavailable"
        SCORER_FALLBACKS_TOTAL.labels(dimension=req.dimension, reason=fallback_reason).inc()
        logger.warning(
            "scorer_fallback_to_hosted",
            dimension=req.dimension,
            reason=fallback_reason,
            error=last_err,
        )
        try:
            raw_hosted, hosted_name = await state.backend.generate_hosted(messages)
            validated_hosted = parse_and_validate_score(
                raw_text=raw_hosted,
                dimension=req.dimension,
                allowed_evidence_ids=allowed_ids,
                rubric_version=rubric_ver,
                model_name=hosted_name,
                features=req.features,
            )
            SCORER_REQUESTS_TOTAL.labels(dimension=req.dimension, outcome="hosted_fallback").inc()
            return JSONResponse(content=validated_hosted.model_dump(mode="json"))
        except (httpx.HTTPError, RuntimeError, ValueError, KeyError) as exc:
            SCORER_ABSTAINS_TOTAL.labels(dimension=req.dimension).inc()
            SCORER_REQUESTS_TOTAL.labels(dimension=req.dimension, outcome="abstain_failed").inc()
            logger.exception("scorer_abstain_after_fallback", dimension=req.dimension, error=str(exc))
            return JSONResponse(
                content=AbstainResponse(
                    abstain=True,
                    reason=f"Primary model and hosted fallback failed validation: {exc}",
                ).model_dump()
            )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready(response: Response) -> dict[str, Any]:
    rubrics = list_available_rubrics()
    if not rubrics:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "reason": "no_rubrics_found"}
    return {"status": "ready", "rubrics": rubrics}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
