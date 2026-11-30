from pydantic import BaseModel
from typing import Literal, Optional
from datetime import datetime

class TraceRecord(BaseModel):
    run_id: str
    step_id: int
    parent_step: Optional[int] = None
    agent: str
    kind: Literal["tool_call", "llm_call", "decision"]
    tool: Optional[str] = None
    input: str | dict | None = None
    output: str | dict | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    retries: int = 0
    model: Optional[str] = None
    cache_hit: bool = False
    error: Optional[str] = None
    ts: datetime