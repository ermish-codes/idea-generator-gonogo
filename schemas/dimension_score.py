from typing import Literal

from pydantic import BaseModel, Field

Dimension = Literal[
    "demand_pain", "competition", "differentiation",
    "feasibility", "risk", "learning"
]

class DimensionScore(BaseModel):
    dimension: Dimension
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str]
    features: dict = Field(default_factory=dict)
    reason: str
    rubric_version: str
    model: str

    def model_post_init(self, __context, /):
        if not self.evidence_ids:
            raise ValueError("scorer must abstain (no evidence_ids)")