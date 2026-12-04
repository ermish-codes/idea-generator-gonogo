"""Unit tests for append-only JSONL trace_writer."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from schemas.trace import TraceRecord
from services.agentops.src.trace_writer import (
    list_runs,
    read_trace,
    replay_run,
    trace_exists,
    write_trace,
    write_traces,
)


def _rec(run_id: str, step_id: int, agent: str = "demand_pain") -> TraceRecord:
    return TraceRecord(
        run_id=run_id,
        step_id=step_id,
        agent=agent,
        kind="llm_call",
        tokens_in=100,
        tokens_out=25,
        cost_usd=0.002,
        latency_ms=150,
        ts=datetime(2026, 12, 4, 12, 0, 0, tzinfo=UTC),
    )


def test_write_and_read_trace_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    r1 = _rec("run_rt", 1)
    r2 = _rec("run_rt", 2, agent="risk")
    write_traces([r1, r2])

    assert trace_exists("run_rt") is True
    loaded = read_trace("run_rt")
    assert len(loaded) == 2
    assert loaded[0].step_id == 1
    assert loaded[1].agent == "risk"


def test_trace_file_is_jsonl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    write_traces([_rec("run_jsonl", 1), _rec("run_jsonl", 2)])
    lines = (tmp_path / "run_jsonl.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    for line in lines:
        obj = json.loads(line)
        assert obj["run_id"] == "run_jsonl"


def test_read_missing_run_returns_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    assert trace_exists("missing_run") is False
    assert read_trace("missing_run") == []


def test_list_runs_sorted_by_mtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    write_trace(_rec("run_old", 1))
    old_path = tmp_path / "run_old.jsonl"
    now = time.time()
    os.utime(old_path, (now - 100, now - 100))

    write_trace(_rec("run_new", 1))
    assert list_runs() == ["run_new", "run_old"]


def test_replay_summary_aggregates_correctly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    write_traces([_rec("run_rep", 1, "demand_pain"), _rec("run_rep", 2, "risk")])
    summary = replay_run("run_rep")
    assert summary["steps"] == 2
    assert summary["cost"] == pytest.approx(0.004)
    assert summary["latency"] == 300
    assert summary["agents_used"] == ["demand_pain", "risk"]


def test_concurrent_writes_dont_corrupt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRACE_DIR", str(tmp_path))

    def _worker(idx: int) -> None:
        write_trace(_rec("run_conc", idx))

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(100)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    records = read_trace("run_conc")
    assert len(records) == 100
