"""Shared prometheus metric factory tolerant of module re-imports."""

from __future__ import annotations

from collections.abc import Sequence

from prometheus_client import REGISTRY, Counter, Gauge, Histogram


def safe_counter(
    name: str,
    doc: str,
    labelnames: Sequence[str] = (),
) -> Counter:
    """Create a Counter or return the existing collector if already registered."""
    try:
        return Counter(name, doc, labelnames)
    except ValueError:
        for collector, names in list(REGISTRY._collector_to_names.items()):
            if name in names or f"{name}_total" in names:
                return collector  # type: ignore[return-value]
        raise


def safe_histogram(
    name: str,
    doc: str,
    labelnames: Sequence[str] = (),
    buckets: Sequence[float] | None = None,
) -> Histogram:
    """Create a Histogram or return the existing collector if already registered."""
    try:
        if buckets is not None:
            return Histogram(name, doc, labelnames, buckets=buckets)
        return Histogram(name, doc, labelnames)
    except ValueError:
        for collector, names in list(REGISTRY._collector_to_names.items()):
            if name in names:
                return collector  # type: ignore[return-value]
        raise


def safe_gauge(
    name: str,
    doc: str,
    labelnames: Sequence[str] = (),
) -> Gauge:
    """Create a Gauge or return the existing collector if already registered."""
    try:
        return Gauge(name, doc, labelnames)
    except ValueError:
        for collector, names in list(REGISTRY._collector_to_names.items()):
            if name in names:
                return collector  # type: ignore[return-value]
        raise
