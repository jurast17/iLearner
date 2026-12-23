from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.citation_service import CitationStyleKey

WritingMode = Literal[
    "coursework",
    "scientific_paper",
    "essay",
    "report",
    "general_assignment",
    "creative_writing",
]
DraftStatus = Literal["outline", "drafting", "in_review", "completed"]
SectionStatus = Literal["pending", "drafted", "needs_revision", "approved"]

EvaluatorAssessment = Literal["ready", "minor_revisions", "needs_revision"]
IssueCategory = Literal[
    "citation_integrity",
    "unsupported_claim",
    "tone",
    "repetition",
    "structure",
    "rule_violation",
    "clarity",
]
IssueSeverity = Literal["high", "medium", "low"]
MaverickAngleType = Literal[
    "counterargument",
    "alternative_interpretation",
    "research_gap",
    "methodological_critique",
    "original_framing",
]


class EvaluatorIssue(BaseModel):
    id: str
    category: IssueCategory = "clarity"
    severity: IssueSeverity = "medium"
    location: str = "general"
    description: str
    suggested_action: str


class EvaluatorOutput(BaseModel):
    overall_assessment: EvaluatorAssessment = "minor_revisions"
    revision_required: bool = True
    issues: list[EvaluatorIssue] = Field(default_factory=list)


class MaverickSuggestion(BaseModel):
    id: str
    angle_type: MaverickAngleType = "alternative_interpretation"
    summary: str
    rationale: str
    requires_source_verification: bool = False


class MaverickOutput(BaseModel):
    suggestions: list[MaverickSuggestion] = Field(default_factory=list)


class DraftCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    writing_mode: WritingMode = "coursework"
    citation_style: CitationStyleKey = "dstu-8302-2015"
    max_revision_cycles: int = Field(default=2, ge=0, le=2)


class OutlineSectionInput(BaseModel):
    id: str | None = None
    heading: str = Field(..., min_length=1, max_length=255)
    level: int = Field(default=1, ge=1, le=3)
    instructions: str | None = None
    target_words: int | None = Field(default=400, ge=50, le=20000)
    mapped_source_ids: list[str] = Field(default_factory=list)


class OutlineUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    citation_style: CitationStyleKey | None = None
    sections: list[OutlineSectionInput] = Field(default_factory=list)


class SectionUpdateRequest(BaseModel):
    content_markdown: str
    change_summary: str | None = Field(default="Manual edit", max_length=255)
    status: SectionStatus | None = None


class SectionReviseRequest(BaseModel):
    issue_ids: list[str] = Field(default_factory=list)
    suggestion_ids: list[str] = Field(default_factory=list)
    user_guidance: str | None = Field(default=None, max_length=2000)


class SectionPipelineRequest(BaseModel):
    max_cycles: int | None = Field(default=None, ge=0, le=2)


class DocxExportRequest(BaseModel):
    citation_style: CitationStyleKey | None = None
    include_all_sources: bool = False


class SectionVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    section_id: str
    version_number: int
    content_markdown: str
    change_summary: str | None
    created_by: str
    created_at: datetime


class AgentRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    draft_id: str
    section_id: str | None
    agent_role: str
    cycle_number: int
    model_used: str | None
    structured_output_json: dict[str, Any] | None
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: float
    created_at: datetime


class DraftSectionRead(BaseModel):
    id: str
    draft_id: str
    section_order: int
    heading: str
    level: int
    instructions: str | None
    target_words: int | None
    mapped_source_ids: list[str] = Field(default_factory=list)
    content_markdown: str
    word_count: int
    current_cycle: int
    status: str
    updated_at: datetime


class WritingDraftSummary(BaseModel):
    id: str
    project_id: str
    title: str
    writing_mode: str
    citation_style: str
    status: str
    max_revision_cycles: int
    section_count: int = 0
    total_words: int = 0
    created_at: datetime
    updated_at: datetime


class WritingDraftDetail(WritingDraftSummary):
    outline_json: dict[str, Any] = Field(default_factory=dict)
    sections: list[DraftSectionRead] = Field(default_factory=list)
    agent_runs: list[AgentRunRead] = Field(default_factory=list)


class SectionReviewResponse(BaseModel):
    section_id: str
    cycle_number: int
    evaluator: EvaluatorOutput
    maverick: MaverickOutput
    section_status: str
    agent_runs: list[AgentRunRead] = Field(default_factory=list)


class CitationViolation(BaseModel):
    token: str
    source_id: str | None = None
    section_id: str | None = None
    section_heading: str | None = None
    reason: str


class DraftCitationCheckResponse(BaseModel):
    draft_id: str
    is_export_ready: bool
    valid_cited_source_ids: list[str] = Field(default_factory=list)
    unutilized_source_ids: list[str] = Field(default_factory=list)
    violations: list[CitationViolation] = Field(default_factory=list)
