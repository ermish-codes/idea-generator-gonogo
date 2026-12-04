"""Unit tests for EventBus pub/sub and 200-event ring buffer."""

from __future__ import annotations

import pytest

from services.orchestrator.src.events import EventBus


@pytest.mark.asyncio
async def test_publish_and_subscribe_roundtrip() -> None:
    bus = EventBus()
    q = await bus.subscribe("r1")
    await bus.publish("r1", {"type": "run_started"})
    ev = await q.get()
    assert ev["type"] == "run_started"
    assert ev["run_id"] == "r1"


@pytest.mark.asyncio
async def test_buffer_replays_on_late_subscribe() -> None:
    bus = EventBus()
    await bus.publish("r2", {"type": "step_started", "step": "intake"})
    q = await bus.subscribe("r2")
    ev = await q.get()
    assert ev["step"] == "intake"


@pytest.mark.asyncio
async def test_buffer_caps_at_200() -> None:
    bus = EventBus()
    for i in range(250):
        await bus.publish("r3", {"type": "trace", "idx": i})
    buf = bus.get_buffer("r3")
    assert len(buf) == 200
    assert buf[0]["idx"] == 50
    assert buf[-1]["idx"] == 249


@pytest.mark.asyncio
async def test_unsubscribe_removes_queue() -> None:
    bus = EventBus()
    q = await bus.subscribe("r4")
    await bus.unsubscribe("r4", q)
    await bus.publish("r4", {"type": "run_completed"})
    assert q.empty()
