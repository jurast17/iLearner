from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ProviderName = Literal["antigravity"]
ResearchProviderName = Literal["openalex", "crossref", "semantic_scholar"]
AgentRole = Literal["general", "research", "writing", "evaluation", "creative"]


class ProviderRead(BaseModel):
    id: str | None = None
    provider_name: ProviderName
    display_name: str
    is_configured: bool
    is_active: bool
    masked_api_key: str | None = None
    base_url: str | None = None
    is_external: bool
    requires_api_key: bool
    updated_at: datetime | None = None


class ProviderUpsert(BaseModel):
    provider_name: ProviderName
    api_key: str | None = Field(default=None, max_length=500)
    base_url: str | None = Field(default=None, max_length=500)
    is_active: bool = True
    clear_api_key: bool = False


class ProviderTestResult(BaseModel):
    ok: bool
    provider_name: ProviderName
    model_tested: str
    latency_ms: int | None = None
    message: str
    error_code: str | None = None


class ModelInfo(BaseModel):
    id: str
    name: str
    provider_name: ProviderName
    is_recommended: bool = False


class AgentConfigRead(BaseModel):
    agent_role: AgentRole
    provider_id: str | None = None
    provider_name: ProviderName | None = None
    model_name: str | None = None
    temperature: float = 0.7
    max_tokens: int | None = None
    is_inherited: bool = False
    effective_provider_name: ProviderName | None = None
    effective_model_name: str | None = None


class AgentConfigUpdateItem(BaseModel):
    agent_role: AgentRole
    provider_name: ProviderName = "antigravity"
    model_name: str = Field(..., min_length=1, max_length=255)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128000)


class AgentConfigBatchUpdate(BaseModel):
    configs: list[AgentConfigUpdateItem]


class ModelUsageItem(BaseModel):
    model_used: str
    message_count: int
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float


class UsageSummary(BaseModel):
    total_messages: int
    total_prompt_tokens: int
    total_completion_tokens: int
    total_estimated_cost_usd: float
    by_model: list[ModelUsageItem] = Field(default_factory=list)


class AntigravityQuotaItem(BaseModel):
    group: str
    window: str
    remaining_percent: int | None = None
    reset_info: str | None = None
    raw_line: str


class AntigravityStatusRead(BaseModel):
    installed: bool
    executable_path: str | None = None
    version: str | None = None
    signed_in: bool
    default_model: str
    quota: list[AntigravityQuotaItem] = Field(default_factory=list)
    message: str


class AntigravityLoginResponse(BaseModel):
    started: bool
    message: str


class ResearchProviderRead(BaseModel):
    provider_name: ResearchProviderName
    display_name: str
    is_configured: bool
    is_active: bool
    masked_api_key: str | None = None
    contact_email: str | None = None
    requires_api_key: bool
    updated_at: datetime | None = None


class ResearchProviderUpsert(BaseModel):
    provider_name: ResearchProviderName
    api_key: str | None = Field(default=None, max_length=500)
    contact_email: str | None = Field(default=None, max_length=255)
    is_active: bool = True
    clear_api_key: bool = False
