from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .profile import StudentProfile


class LabeledIdea(BaseModel):
    id: str
    idea_text: str
    profile: StudentProfile
    human_verdict: Literal["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]
    human_score: float | None = None
    human_dimension_scores: dict[str, float] | None = None
    labeler: Literal["A", "B"]
    notes: str | None = None
    category: Literal["clear_go", "clear_no_go", "borderline", "thin_evidence"]
