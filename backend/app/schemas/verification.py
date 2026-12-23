from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VerificationLayer = Literal["similarity", "citations", "claims", "style"]
VerificationSeverity = Literal["high", "medium", "low"]


class VerifyDraftRequest(BaseModel):
    check_similarity: bool = True
    check_citations: bool = True
    check_claims: bool = True
    check_style: bool = True
    include_online_snippets: bool = False


class SimilarityMatch(BaseModel):
    id: str
    section_id: str
    section_heading: str
    quoted_span: str
    matched_source_title: str
    matched_source_url: str | None = None
    matched_source_doi: str | None = None
    matched_source_type: Literal["project_source", "project_document", "online_snippet"]
    similarity_pct: float = Field(..., ge=0.0, le=100.0)


class VerificationIssue(BaseModel):
    id: str
    layer: VerificationLayer
    severity: VerificationSeverity
    section_id: str | None = None
    section_heading: str | None = None
    quoted_span: str | None = None
    description: str
    suggested_action: str
    source_attribution: str | None = None
    source_url: str | None = None


class VerificationSummary(BaseModel):
    similarity_match_count: int = 0
    citation_issue_count: int = 0
    unsupported_claim_count: int = 0
    terminology_issue_count: int = 0
    style_warning_count: int = 0
    total_issues: int = 0
    checked_sources_count: int = 0
    checked_documents_count: int = 0
    online_snippets_checked: int = 0


class LLMClaimFinding(BaseModel):
    section_id: str
    quoted_span: str
    reason: str
    suggested_action: str
    severity: VerificationSeverity = "high"


class LLMTerminologyFinding(BaseModel):
    section_id: str
    term_a: str
    term_b: str
    description: str
    suggested_action: str


class VerificationClaimAudit(BaseModel):
    unsupported_claims: list[LLMClaimFinding] = Field(default_factory=list)
    terminology_inconsistencies: list[LLMTerminologyFinding] = Field(default_factory=list)


class VerificationReportSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    draft_id: str
    scope_summary: str
    summary: VerificationSummary
    model_used: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    created_at: datetime


class VerificationReportRead(VerificationReportSummary):
    similarity_matches: list[SimilarityMatch] = Field(default_factory=list)
    issues: list[VerificationIssue] = Field(default_factory=list)
