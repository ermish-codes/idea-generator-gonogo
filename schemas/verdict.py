from typing import Literal

from pydantic import BaseModel

from .dimension_score import DimensionScore

VerdictLabel = Literal["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]
Stability = Literal["STABLE", "BORDERLINE"]

class GateResult(BaseModel):
    evidence: Literal["pass", "fail"]
    feasibility: Literal["pass", "fail"]
    risk: Literal["pass", "fail"]
    duplicate: Literal["pass", "fail"]

class WhatWouldMakeGo(BaseModel):
    change: str
    new_score: float
    new_verdict: VerdictLabel

class Sensitivity(BaseModel):
    runs: int
    flipped: int

class Versions(BaseModel):
    engine: str
    rubrics: str
    profile_weights: str

class Verdict(BaseModel):
    idea_id: str
    version: int
    run_id: str
    verdict: VerdictLabel
    stability: Stability
    score: float
    confidence: float
    gates: GateResult
    weights: dict[str, float]
    thresholds: dict[str, float]
    scores: list[DimensionScore]
    weakest_dimension: str | None
    what_would_make_go: list[WhatWouldMakeGo]
    sensitivity: Sensitivity
    versions: Versions