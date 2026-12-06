from datetime import date
from typing import Literal

from pydantic import BaseModel


class IdeaCard(BaseModel):
    id: str                          # "card_8f21"
    name: str
    summary: str
    problem: str
    customer: str
    niche_tags: list[str]
    stage: Literal["launched", "seed", "unknown"] = "unknown"
    funding_usd: int | None = None
    source: str
    url: str
    published_at: date | None = None
    fetched_at: date
    text: str