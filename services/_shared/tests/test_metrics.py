"""Unit tests for idempotent Prometheus metric factories."""

from __future__ import annotations

from services._shared.metrics import safe_counter, safe_gauge, safe_histogram


def test_safe_counter_idempotent() -> None:
    c1 = safe_counter("test_shared_idem_counter", "doc")
    c2 = safe_counter("test_shared_idem_counter", "doc")
    assert c1 is c2


def test_safe_counter_different_names() -> None:
    c1 = safe_counter("test_shared_diff_a", "doc a")
    c2 = safe_counter("test_shared_diff_b", "doc b")
    assert c1 is not c2


def test_safe_histogram_idempotent() -> None:
    h1 = safe_histogram("test_shared_idem_hist", "doc")
    h2 = safe_histogram("test_shared_idem_hist", "doc")
    assert h1 is h2


def test_safe_gauge_idempotent() -> None:
    g1 = safe_gauge("test_shared_idem_gauge", "doc")
    g2 = safe_gauge("test_shared_idem_gauge", "doc")
    assert g1 is g2


def test_safe_counter_with_labels_idempotent() -> None:
    c1 = safe_counter("test_shared_lbl_counter", "doc", ("dim", "outcome"))
    c2 = safe_counter("test_shared_lbl_counter", "doc", ("dim", "outcome"))
    assert c1 is c2
    c1.labels(dim="risk", outcome="success").inc()
