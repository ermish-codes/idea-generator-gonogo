"""Pydantic schemas for M6i ingestion runs and M7 niches & trend time series."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

TrendLabel = Literal["rising", "flat", "saturated"]


class Niche(BaseModel):
    """Named niche clustered from idea cards in M7."""

    id: str
    name: str
    description: str = ""
    size: int = Field(ge=0)
    trend_slope: float
    trend_label: TrendLabel
    top_tags: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class NicheStats(BaseModel):
    """Monthly time series point for a niche (niche_stats table)."""

    niche_id: str
    month: str  # YYYY-MM
    launches: int = Field(ge=0)
    mentions: int = Field(ge=0)


class NicheGap(BaseModel):
    """Actionable market gap identified by M7 feeding M8 and M9."""

    gap_id: str
    niche_id: str
    niche_name: str
    trend_label: TrendLabel
    problem_summary: str
    gap_score: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(default_factory=list)
    sample_complaints: list[str] = Field(default_factory=list)


class IngestionRun(BaseModel):
    """Record of an ingestion run (ingestion_runs table)."""

    run_id: str
    source: str
    added: int = Field(ge=0)
    dropped: int = Field(ge=0)
    status: Literal["running", "completed", "failed"] = "completed"
    started_at: datetime | None = None
    finished_at: datetime | None = None
