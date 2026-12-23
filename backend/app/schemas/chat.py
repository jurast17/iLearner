from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.provider import AgentRole


class ChatMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    model_used: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    created_at: datetime


class ChatStreamRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=20000)
    agent_role: AgentRole = "general"
    include_documents: bool = True
    document_ids: list[str] | None = None
