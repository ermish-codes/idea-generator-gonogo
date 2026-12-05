"""Async HTTP client proxying gateway requests to M3 Orchestrator."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import HTTPException, status
from prometheus_client import Counter, Histogram

GATEWAY_PROXY_REQUESTS_TOTAL = Counter(
    "gateway_proxy_requests_total",
    "Total requests proxied to upstream services",
    ["upstream", "status"],
)
GATEWAY_PROXY_LATENCY_SECONDS = Histogram(
    "gateway_proxy_latency_seconds",
    "Latency of proxied upstream requests in seconds",
    ["upstream"],
)


class OrchestratorClient:
    """Thin async HTTP client for M3 Orchestrator (port 8003)."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.client = httpx.AsyncClient(timeout=300.0)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        start = time.perf_counter()
        url = f"{self.base_url}{path}"
        status_label = "500"
        try:
            resp = await self.client.request(
                method, url, json=json_body, timeout=timeout
            )
            status_label = str(resp.status_code)
            if 400 <= resp.status_code < 500:
                try:
                    detail: Any = resp.json().get("detail", resp.text)
                except ValueError:
                    detail = resp.text
                raise HTTPException(status_code=resp.status_code, detail=detail)
            if resp.status_code >= 500:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="orchestrator error",
                )
            return dict(resp.json())
        except httpx.TimeoutException as exc:
            status_label = "504"
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="orchestrator timeout",
            ) from exc
        except httpx.HTTPError as exc:
            status_label = "502"
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="orchestrator error",
            ) from exc
        finally:
            elapsed = time.perf_counter() - start
            GATEWAY_PROXY_REQUESTS_TOTAL.labels(
                upstream="orchestrator", status=status_label
            ).inc()
            GATEWAY_PROXY_LATENCY_SECONDS.labels(upstream="orchestrator").observe(
                elapsed
            )

    async def validate(
        self, idea_text: str, profile: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/validate",
            json_body={"idea_text": idea_text, "profile": profile},
            timeout=300.0,
        )

    async def discover(
        self, niche: str | None, profile: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/discover",
            json_body={"niche": niche, "profile": profile},
            timeout=30.0,
        )

    async def get_run(self, run_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/runs/{run_id}", timeout=30.0)

    @asynccontextmanager
    async def events(self, run_id: str) -> AsyncIterator[httpx.Response]:
        url = f"{self.base_url}/runs/{run_id}/events"
        try:
            async with self.client.stream("GET", url, timeout=None) as resp:
                if 400 <= resp.status_code < 500:
                    raise HTTPException(
                        status_code=resp.status_code, detail="run not found"
                    )
                if resp.status_code >= 500:
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail="orchestrator error",
                    )
                yield resp
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="orchestrator timeout",
            ) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="orchestrator error",
            ) from exc

    async def approve(
        self, run_id: str, action: str, decision: str
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/runs/{run_id}/approve",
            json_body={"action": action, "decision": decision},
            timeout=30.0,
        )

    async def answer(
        self, run_id: str, question_id: str, answer: str
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/runs/{run_id}/answer",
            json_body={"question_id": question_id, "answer": answer},
            timeout=30.0,
        )

    async def challenge(
        self, idea_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/ideas/{idea_id}/challenge",
            json_body=payload,
            timeout=30.0,
        )

    async def whatif(
        self, idea_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/ideas/{idea_id}/whatif",
            json_body=payload,
            timeout=30.0,
        )

    async def list_runs(self) -> dict[str, Any]:
        return await self._request("GET", "/runs", timeout=30.0)

    async def close(self) -> None:
        await self.client.aclose()
