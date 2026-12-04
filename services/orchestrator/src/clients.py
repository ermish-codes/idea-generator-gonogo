"""Async HTTP service clients with retries, timeouts, and M13 trace logging."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
import structlog
from tenacity import retry, stop_after_attempt, wait_exponential

from services.orchestrator.src.state_machine import RunContext

log = structlog.get_logger()


class ServiceClients:
    """Async HTTP wrapper around M6/mock-kb, M9, M11, M12, and M13 services."""

    def __init__(
        self,
        kb_url: str,
        scorer_url: str,
        verdict_url: str,
        critic_url: str,
        agentops_url: str,
        timeout: float = 300.0,
    ) -> None:
        self.kb_url = kb_url.rstrip("/")
        self.scorer_url = scorer_url.rstrip("/")
        self.verdict_url = verdict_url.rstrip("/")
        self.critic_url = critic_url.rstrip("/")
        self.agentops_url = agentops_url.rstrip("/")
        self.timeout = timeout
        self.client = httpx.AsyncClient(timeout=timeout)

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(min=0.2, max=2.0), reraise=True)
    async def search(
        self,
        query: str,
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        r = await self.client.post(
            f"{self.kb_url}/search",
            json={"query": query, "top_k": top_k, "filters": filters or {}},
        )
        r.raise_for_status()
        return dict(r.json())

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(min=0.2, max=2.0), reraise=True)
    async def score(
        self,
        idea_text: str,
        profile: dict[str, Any],
        evidence: list[dict[str, Any]],
    ) -> dict[str, Any]:
        r = await self.client.post(
            f"{self.scorer_url}/score",
            json={"idea_text": idea_text, "profile": profile, "evidence": evidence},
            timeout=300.0,
        )
        r.raise_for_status()
        return dict(r.json())

    async def verdict(self, payload: dict[str, Any]) -> dict[str, Any]:
        r = await self.client.post(f"{self.verdict_url}/verdict", json=payload, timeout=30.0)
        r.raise_for_status()
        return dict(r.json())

    async def whatif(self, payload: dict[str, Any]) -> dict[str, Any]:
        r = await self.client.post(f"{self.verdict_url}/whatif", json=payload, timeout=30.0)
        r.raise_for_status()
        return dict(r.json())

    async def check_claims(
        self, claims: list[dict[str, Any]], evidence_pool: list[dict[str, Any]]
    ) -> dict[str, Any]:
        r = await self.client.post(
            f"{self.critic_url}/check",
            json={"claims": claims, "evidence_pool": evidence_pool},
        )
        r.raise_for_status()
        return dict(r.json())

    async def sanitize(self, text: str) -> dict[str, Any]:
        r = await self.client.post(f"{self.critic_url}/sanitize", json={"text": text})
        r.raise_for_status()
        return dict(r.json())

    async def rail(self, text: str, kind: str = "idea") -> dict[str, Any]:
        r = await self.client.post(
            f"{self.critic_url}/rail",
            json={"text": text, "kind": kind},
        )
        r.raise_for_status()
        return dict(r.json())

    async def rail_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        r = await self.client.post(
            f"{self.critic_url}/rail",
            json={"profile": profile},
        )
        r.raise_for_status()
        return dict(r.json())

    async def approve_check(
        self, action: str, remaining_usd: float, spent_usd: float
    ) -> dict[str, Any]:
        r = await self.client.post(
            f"{self.critic_url}/approve-check",
            json={
                "action": action,
                "run_budget_remaining_usd": remaining_usd,
                "run_spent_usd": spent_usd,
            },
        )
        r.raise_for_status()
        return dict(r.json())

    async def trace(self, record: dict[str, Any]) -> None:
        try:
            await self.client.post(f"{self.agentops_url}/trace", json=record, timeout=5.0)
        except (httpx.HTTPError, OSError) as exc:
            log.warning("trace_write_failed", error=str(exc))

    async def budget_start(self, run_id: str) -> None:
        try:
            await self.client.post(
                f"{self.agentops_url}/budget/start",
                json={"run_id": run_id},
                timeout=5.0,
            )
        except (httpx.HTTPError, OSError) as exc:
            log.warning("budget_start_failed", error=str(exc))

    async def budget_record(
        self,
        run_id: str,
        tokens_in: int,
        tokens_out: int,
        cost_usd: float,
        pages: int = 0,
    ) -> None:
        try:
            await self.client.post(
                f"{self.agentops_url}/budget/record",
                json={
                    "run_id": run_id,
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "cost_usd": cost_usd,
                    "pages": pages,
                },
                timeout=5.0,
            )
        except (httpx.HTTPError, OSError) as exc:
            log.warning("budget_record_failed", error=str(exc))

    async def budget_check(self, run_id: str) -> dict[str, Any]:
        r = await self.client.post(
            f"{self.agentops_url}/budget/check",
            json={"run_id": run_id},
            timeout=5.0,
        )
        r.raise_for_status()
        return dict(r.json())

    async def close(self) -> None:
        await self.client.aclose()


async def write_trace_step(
    clients: ServiceClients,
    ctx: RunContext,
    agent: str,
    kind: str,
    tool: str | None,
    input_val: Any,
    output_val: Any,
    tokens_in: int = 0,
    tokens_out: int = 0,
    cost_usd: float = 0.0,
    latency_ms: int = 0,
    error: str | None = None,
) -> None:
    """Emit a TraceRecord to M13 and update RunContext and budget counters."""
    record: dict[str, Any] = {
        "run_id": ctx.run_id,
        "step_id": ctx.next_step_id(),
        "parent_step": None,
        "agent": agent,
        "kind": kind,
        "tool": tool,
        "input": input_val if isinstance(input_val, str) else str(input_val)[:500],
        "output": output_val if isinstance(output_val, str) else str(output_val)[:500],
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": cost_usd,
        "latency_ms": latency_ms,
        "retries": 0,
        "model": None,
        "cache_hit": False,
        "error": error,
        "ts": datetime.now(UTC).isoformat(),
    }
    await clients.trace(record)
    await clients.budget_record(ctx.run_id, tokens_in, tokens_out, cost_usd)
    ctx.spent_usd = round(ctx.spent_usd + cost_usd, 6)
    ctx.tokens_in += tokens_in
    ctx.tokens_out += tokens_out
