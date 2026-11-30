from pydantic import BaseModel, HttpUrl
from datetime import date
from typing import Literal, Optional

class IdeaCard(BaseModel):
    id: str                          # "card_8f21"
    name: str
    summary: str
    problem: str
    customer: str
    niche_tags: list[str]
    stage: Literal["launched", "seed", "unknown"] = "unknown"
    funding_usd: Optional[int] = None
    source: str
    url: str
    published_at: Optional[date] = None
    fetched_at: date
    text: str