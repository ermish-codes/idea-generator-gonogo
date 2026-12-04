"""Versioned rubric loader for M10 Scoring Model and M10t fine-tuning."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

_REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class RubricSpec:
    dimension: str
    version: int
    rubric_version: str
    anchors: dict[int, str]
    features: list[str]
    examples: list[dict[str, Any]]


def get_rubrics_dir() -> Path:
    return Path(os.getenv("RUBRICS_DIR", str(_REPO_ROOT / "rubrics")))


def load_rubric(dimension: str, rubrics_dir: Path | None = None) -> RubricSpec:
    """Load a dimension's YAML rubric from rubrics/<dimension>.yaml."""
    base = rubrics_dir or get_rubrics_dir()
    path = base / f"{dimension}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"Rubric file not found for dimension '{dimension}': {path}")

    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    version = int(raw.get("version", 1))
    rubric_ver = str(raw.get("rubric_version") or f"{dimension}@v{version}")
    anchors_raw = raw.get("anchors") or {}
    anchors = {int(k): str(v) for k, v in anchors_raw.items()}
    features = [str(f) for f in (raw.get("features") or [])]
    examples = list(raw.get("examples") or [])
    return RubricSpec(
        dimension=dimension,
        version=version,
        rubric_version=rubric_ver,
        anchors=anchors,
        features=features,
        examples=examples,
    )


def list_available_rubrics(rubrics_dir: Path | None = None) -> list[str]:
    base = rubrics_dir or get_rubrics_dir()
    if not base.is_dir():
        return []
    return sorted(p.stem for p in base.glob("*.yaml"))
