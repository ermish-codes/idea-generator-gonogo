"""Append-only JSONL trace store under traces/{run_id}.jsonl."""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.trace import TraceRecord

_LOCKS_GUARD = threading.Lock()
_RUN_LOCKS: dict[str, threading.Lock] = {}


def get_trace_dir() -> Path:
    """Return configured trace directory (TRACE_DIR env or ./traces)."""
    raw = os.getenv("TRACE_DIR", str(_REPO_ROOT / "traces"))
    path = Path(raw)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _get_lock(run_id: str) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _RUN_LOCKS.get(run_id)
        if lock is None:
            lock = threading.Lock()
            _RUN_LOCKS[run_id] = lock
        return lock


def _trace_path(run_id: str) -> Path:
    return get_trace_dir() / f"{run_id}.jsonl"


def write_trace(record: TraceRecord) -> None:
    """Append one JSON-serialized TraceRecord line and flush immediately.

    Uses a per-run_id threading.Lock so concurrent writes across threads stay
    atomic even on Windows where POSIX O_APPEND atomicity does not apply.
    """
    path = _trace_path(record.run_id)
    line = record.model_dump_json() + "\n"
    lock = _get_lock(record.run_id)
    with lock, path.open("a", encoding="utf-8") as fh:
        fh.write(line)
        fh.flush()


def write_traces(records: list[TraceRecord]) -> None:
    """Append multiple TraceRecords to their respective run JSONL files."""
    for record in records:
        write_trace(record)


def read_trace(run_id: str) -> list[TraceRecord]:
    """Read all TraceRecords for a run_id; returns [] if file is missing."""
    path = _trace_path(run_id)
    if not path.is_file():
        return []
    records: list[TraceRecord] = []
    with path.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            stripped = raw_line.strip()
            if stripped:
                records.append(TraceRecord.model_validate_json(stripped))
    return records


def trace_exists(run_id: str) -> bool:
    """Return True iff the JSONL trace file exists for run_id."""
    return _trace_path(run_id).is_file()


def list_runs() -> list[str]:
    """List all run_ids in TRACE_DIR sorted by modification time descending."""
    trace_dir = get_trace_dir()
    files = [p for p in trace_dir.iterdir() if p.is_file() and p.suffix == ".jsonl"]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [p.stem for p in files]


def replay_run(run_id: str) -> dict[str, Any]:
    """Summarize a recorded run from its JSONL trace file."""
    records = read_trace(run_id)
    total_cost = round(sum(r.cost_usd for r in records), 6)
    total_latency = sum(r.latency_ms for r in records)
    agents_used = sorted({r.agent for r in records})
    return {
        "run_id": run_id,
        "records": [r.model_dump(mode="json") for r in records],
        "cost": total_cost,
        "latency": total_latency,
        "steps": len(records),
        "agents_used": agents_used,
    }
