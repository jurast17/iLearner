from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.project import AcademicMode

CitationStyle = Literal["dstu-8302-2015", "apa-7", "mla", "chicago", "harvard", "custom"]
ConfidenceStatus = Literal["explicit", "inferred", "uncertain"]


class MarginsMm(BaseModel):
    top: float | None = 20.0
    bottom: float | None = 20.0
    left: float | None = 30.0
    right: float | None = 15.0


class FormattingRules(BaseModel):
    font_family: str | None = "Times New Roman"
    font_size_pt: float | None = 14.0
    line_spacing: float | None = 1.5
    margins_mm: MarginsMm = Field(default_factory=MarginsMm)
    alignment: str | None = "justify"


class LengthLimits(BaseModel):
    min_pages: int | None = None
    max_pages: int | None = None
    min_words: int | None = None
    max_words: int | None = None


class SourceRequirements(BaseModel):
    min_total_sources: int | None = None
    min_foreign_sources: int | None = None
    max_age_years: int | None = None
    required_source_types: list[str] = Field(default_factory=list)


class LanguageRestrictions(BaseModel):
    allowed_languages: list[str] = Field(default_factory=lambda: ["uk", "en"])
    excluded_languages: list[str] = Field(default_factory=list)


class DomainRestrictions(BaseModel):
    excluded_domains: list[str] = Field(default_factory=list)


class UniversityRules(BaseModel):
    document_structure: list[str] = Field(default_factory=list)
    formatting: FormattingRules = Field(default_factory=FormattingRules)
    citation_style: CitationStyle = "dstu-8302-2015"
    length_limits: LengthLimits = Field(default_factory=LengthLimits)
    source_requirements: SourceRequirements = Field(default_factory=SourceRequirements)
    language_restrictions: LanguageRestrictions = Field(default_factory=LanguageRestrictions)
    domain_restrictions: DomainRestrictions = Field(default_factory=DomainRestrictions)
    submission_notes: str | None = None


class ConfidenceEntry(BaseModel):
    status: ConfidenceStatus = "uncertain"
    quote: str | None = None
    note: str | None = None


class ParseRequirementsRequest(BaseModel):
    project_document_id: str


class ParsedRequirementsDraft(BaseModel):
    suggested_name: str
    suggested_institution: str | None = None
    suggested_academic_mode: AcademicMode = "coursework"
    source_document_id: str
    rules: UniversityRules
    confidence_map: dict[str, ConfidenceEntry]
    model_used: str
    was_truncated: bool = False
    truncation_warning: str | None = None


class UniversityProfileCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    institution: str | None = Field(default=None, max_length=255)
    academic_mode: AcademicMode = "general"
    source_document_id: str | None = None
    rules: UniversityRules
    confidence_map: dict[str, ConfidenceEntry] = Field(default_factory=dict)
    is_reusable_template: bool = True
    attach_to_project_id: str | None = None


class UniversityProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    institution: str | None = Field(default=None, max_length=255)
    academic_mode: AcademicMode | None = None
    rules: UniversityRules | None = None
    confidence_map: dict[str, ConfidenceEntry] | None = None
    is_reusable_template: bool | None = None


class UniversityProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    institution: str | None
    academic_mode: str
    source_document_id: str | None
    rules: UniversityRules
    confidence_map: dict[str, ConfidenceEntry]
    is_reusable_template: bool
    created_at: datetime
    updated_at: datetime


class AttachProjectProfileRequest(BaseModel):
    university_profile_id: str | None = None
