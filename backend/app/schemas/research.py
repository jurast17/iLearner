from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PeerReviewStatus = Literal["verified", "unverified", "not_applicable"]
VerificationSource = Literal["openalex", "crossref", "manual"]
SourceType = Literal["journal-article", "book", "chapter", "thesis", "webpage"]


class AuthorSchema(BaseModel):
    family: str = ""
    given: str = ""
    literal: str | None = None


class SourceCandidate(BaseModel):
    doi: str | None = None
    openalex_id: str | None = None
    title: str
    authors: list[AuthorSchema] = Field(default_factory=list)
    publication_year: int | None = None
    venue: str | None = None
    language: str | None = None
    source_type: str = "journal-article"
    url: str | None = None
    abstract: str | None = None
    is_verified: bool = False
    verification_source: VerificationSource = "openalex"
    peer_review_status: PeerReviewStatus = "unverified"
    csl_json: dict[str, Any] = Field(default_factory=dict)


class ResearchSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    expand_queries: bool = False
    max_results: int = Field(default=15, ge=1, le=50)
    min_year: int | None = Field(default=None, ge=1800, le=2100)
    max_year: int | None = Field(default=None, ge=1800, le=2100)
    languages: list[str] | None = None
    source_types: list[str] | None = None
    apply_profile_rules: bool = True


class ResearchSearchResponse(BaseModel):
    query: str
    expanded_queries: list[str] = Field(default_factory=list)
    results: list[SourceCandidate] = Field(default_factory=list)
    filtered_out_count: int = 0
    filter_breakdown: dict[str, int] = Field(default_factory=dict)
    applied_profile_name: str | None = None
    provider_notices: list[str] = Field(default_factory=list)


class VerifyDoiRequest(BaseModel):
    doi: str = Field(..., min_length=3, max_length=255)


class ProjectSourceCreate(BaseModel):
    doi: str | None = Field(default=None, max_length=255)
    openalex_id: str | None = Field(default=None, max_length=255)
    title: str = Field(..., min_length=1, max_length=2000)
    authors: list[AuthorSchema] = Field(default_factory=list)
    publication_year: int | None = Field(default=None, ge=1400, le=2100)
    venue: str | None = Field(default=None, max_length=500)
    language: str | None = Field(default=None, max_length=16)
    source_type: str = Field(default="journal-article", max_length=50)
    url: str | None = Field(default=None, max_length=1000)
    abstract: str | None = None
    is_verified: bool = False
    verification_source: VerificationSource = "manual"
    peer_review_status: PeerReviewStatus = "unverified"
    csl_json: dict[str, Any] = Field(default_factory=dict)
    user_notes: str | None = None


class ProjectSourceUpdate(BaseModel):
    user_notes: str | None = None
    language: str | None = Field(default=None, max_length=16)
    venue: str | None = Field(default=None, max_length=500)


class ProjectSourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    doi: str | None
    openalex_id: str | None
    title: str
    authors: list[AuthorSchema] = Field(default_factory=list)
    publication_year: int | None
    venue: str | None
    language: str | None
    source_type: str
    url: str | None
    abstract: str | None
    is_verified: bool
    verification_source: str | None
    peer_review_status: str
    csl_json: dict[str, Any] = Field(default_factory=dict)
    user_notes: str | None
    created_at: datetime


class FormattedCitationItem(BaseModel):
    source_id: str
    title: str
    in_text: str
    bibliography: str


class FormattedBibliographyResponse(BaseModel):
    style: str
    style_label: str
    bibliography_text: str
    entries: list[FormattedCitationItem] = Field(default_factory=list)
