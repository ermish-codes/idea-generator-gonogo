# ADR 005: State Machine + Event Bus for Workflow Orchestration

- **Title:** State machine + event bus for workflow orchestration
- **Status:** Accepted
- **Date:** 2026-12-04

## Context

The platform runs two multi-step workflows (Validate and Discover) that coordinate parallel agents, stream live SSE updates, and enforce budget and human-approval gates.

## Options

1. **LangGraph** — Graph execution framework.
2. **Custom state machine with `asyncio`** — Explicit `RunState`/`StepKind` state machine, `RunContext`, and an in-memory ring-buffer `EventBus`.
3. **Temporal** — Durable workflow engine.

## Decision

**Option (2) — Custom state machine with `asyncio` — no external workflow runtime, all state in Python, replayable via JSONL traces.**

## Why

LangGraph adds a heavy dependency and obscures the state machine from grading. Temporal is operational overkill for a 2-week university project. A custom `asyncio` state machine is transparent, fast to unit-test with `FakeServiceClients`, and directly demonstrates the orchestration deliverable M3 requires.

## Cost

More explicit Python code, where every state transition and step completion must be maintained manually. Accepted.
