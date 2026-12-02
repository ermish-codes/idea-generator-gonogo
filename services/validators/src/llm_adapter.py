"""LLM adapter with Ollama primary client and optional OpenAI-compatible fallback."""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

OLLAMA_SEMAPHORE = asyncio.Semaphore(4)


class LLMClient(Protocol):
    """Protocol for async structured-JSON LLM clients."""

    async def complete(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        *,
        dimension: str = "unknown",
    ) -> dict[str, Any]: ...


def _log_llm_call(
    *,
    model: str,
    dimension: str,
    latency_ms: int,
    tokens_in: int,
    tokens_out: int,
    error: str | None,
    fallback_used: bool,
) -> None:
    record = {
        "ts": datetime.now(UTC).isoformat(),
        "model": model,
        "dimension": dimension,
        "latency_ms": latency_ms,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cache_hit": False,
        "error": error,
        "fallback_used": fallback_used,
    }
    print(json.dumps(record), flush=True)


def _parse_json_content(raw_content: str) -> dict[str, Any]:
    text = raw_content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise TypeError("LLM response JSON must be an object")
    return parsed


class OllamaClient:
    """Async httpx client for Ollama /api/chat in JSON mode."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 240.0,
    ) -> None:
        self.base_url: str = str(
            base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        ).rstrip("/")
        self.model: str = str(model or os.getenv("OLLAMA_MODEL", "llama3.2:3b"))
        self.timeout_seconds = timeout_seconds

    async def complete(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        *,
        dimension: str = "unknown",
    ) -> dict[str, Any]:
        _ = json_schema
        start = time.perf_counter()
        tokens_in = 0
        tokens_out = 0
        try:
            async with OLLAMA_SEMAPHORE, httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                        "format": "json",
                        "stream": False,
                        "options": {"temperature": 0, "num_predict": 256},
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
            tokens_in = int(payload.get("prompt_eval_count", 0))
            tokens_out = int(payload.get("eval_count", 0))
            content = str(payload["message"]["content"])
            result = _parse_json_content(content)
            _log_llm_call(
                model=self.model,
                dimension=dimension,
                latency_ms=int((time.perf_counter() - start) * 1000),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                error=None,
                fallback_used=False,
            )
            return result
        except httpx.TimeoutException as exc:
            err_msg = f"scorer timeout after {int(self.timeout_seconds)}s"
            _log_llm_call(
                model=self.model,
                dimension=dimension,
                latency_ms=int((time.perf_counter() - start) * 1000),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                error=err_msg,
                fallback_used=False,
            )
            raise TimeoutError(err_msg) from exc
        except Exception as exc:
            _log_llm_call(
                model=self.model,
                dimension=dimension,
                latency_ms=int((time.perf_counter() - start) * 1000),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                error=str(exc) or type(exc).__name__,
                fallback_used=False,
            )
            raise


class OpenAICompatibleClient:
    """Async httpx client for OpenAI-compatible fallback endpoints."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 90.0,
    ) -> None:
        self.api_key: str = str(api_key or os.getenv("OPENAI_API_KEY", ""))
        self.base_url: str = str(
            base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self.model: str = str(
            model
            or os.getenv("SCORER_FALLBACK_MODEL")
            or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        )
        self.timeout_seconds = timeout_seconds

    async def complete(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        *,
        dimension: str = "unknown",
    ) -> dict[str, Any]:
        _ = json_schema
        start = time.perf_counter()
        tokens_in = 0
        tokens_out = 0
        try:
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                        "response_format": {"type": "json_object"},
                        "temperature": 0,
                        "max_tokens": 512,
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
            usage = payload.get("usage", {})
            tokens_in = int(usage.get("prompt_tokens", 0))
            tokens_out = int(usage.get("completion_tokens", 0))
            content = str(payload["choices"][0]["message"]["content"])
            result = _parse_json_content(content)
            _log_llm_call(
                model=self.model,
                dimension=dimension,
                latency_ms=int((time.perf_counter() - start) * 1000),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                error=None,
                fallback_used=True,
            )
            return result
        except Exception as exc:
            _log_llm_call(
                model=self.model,
                dimension=dimension,
                latency_ms=int((time.perf_counter() - start) * 1000),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                error=str(exc),
                fallback_used=True,
            )
            raise


class FallbackLLMClient:
    """Wraps primary LLMClient with an optional fallback LLMClient."""

    def __init__(self, primary: LLMClient, fallback: LLMClient) -> None:
        self.primary = primary
        self.fallback = fallback

    async def complete(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        *,
        dimension: str = "unknown",
    ) -> dict[str, Any]:
        try:
            return await self.primary.complete(
                system, user, json_schema, dimension=dimension
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError, json.JSONDecodeError, OSError):
            return await self.fallback.complete(
                system, user, json_schema, dimension=dimension
            )


def get_client() -> LLMClient:
    """Return OllamaClient, or FallbackLLMClient if SCORER_FALLBACK_MODEL is set."""
    primary = OllamaClient()
    fallback_model = os.getenv("SCORER_FALLBACK_MODEL", "").strip()
    if fallback_model:
        return FallbackLLMClient(
            primary=primary,
            fallback=OpenAICompatibleClient(model=fallback_model),
        )
    return primary
