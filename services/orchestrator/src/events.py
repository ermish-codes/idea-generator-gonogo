"""In-memory ring-buffer EventBus for SSE streaming with optional Redis pub/sub.

Documented event types:
- run_started {workflow, profile}
- step_started {step, agent}
- step_completed {step, duration_ms}
- trace {step_id, agent, kind, tool}
- token_usage {tokens_in, tokens_out, cost_usd, cumulative_usd}
- approval_required {action, cost_usd, reason}
- debate_round {round, n_ideas, n_survived}
- idea_scored {idea_id, verdict, score}
- verdict_ready {verdict, score, stability, idea_id, version}
- run_completed {result}
- error {step, message}
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any


class EventBus:
    """Per-run event bus with a 200-event ring buffer for late SSE subscribers."""

    def __init__(self, redis_url: str | None = None) -> None:
        self._buffers: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)
        self._lock = asyncio.Lock()
        self.redis_url = redis_url

    async def publish(self, run_id: str, event: dict[str, Any]) -> None:
        """Append event to ring buffer and fan out to active subscribers."""
        enriched = {
            "run_id": run_id,
            "ts": datetime.now(UTC).isoformat(),
            **event,
        }
        async with self._lock:
            buf = self._buffers[run_id]
            buf.append(enriched)
            if len(buf) > 200:
                buf.pop(0)
            for q in self._subscribers[run_id]:
                try:
                    q.put_nowait(enriched)
                except asyncio.QueueFull:
                    pass

    async def subscribe(self, run_id: str) -> asyncio.Queue[dict[str, Any]]:
        """Subscribe to run_id events, replaying buffered history first."""
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=500)
        async with self._lock:
            self._subscribers[run_id].append(q)
            for existing in self._buffers.get(run_id, []):
                try:
                    q.put_nowait(existing)
                except asyncio.QueueFull:
                    pass
        return q

    async def unsubscribe(
        self, run_id: str, q: asyncio.Queue[dict[str, Any]]
    ) -> None:
        """Remove subscriber queue for run_id."""
        async with self._lock:
            subs = self._subscribers.get(run_id, [])
            if q in subs:
                subs.remove(q)

    def get_buffer(self, run_id: str) -> list[dict[str, Any]]:
        """Return a shallow copy of buffered events for run_id."""
        return list(self._buffers.get(run_id, []))
