from pydantic import BaseModel
from datetime import date

class EvidenceItem(BaseModel):
    evidence_id: str        # "card_8f21#c2"
    card_id: str
    quote: str
    source: str
    url: str
    retrieved_at: date