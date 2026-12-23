from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PresentationType = Literal[
    "coursework_defense",
    "seminar",
    "lecture",
    "research_presentation",
    "general",
]

PresentationTheme = Literal[
    "classic_navy",
    "clean_slate",
    "warm_ivory",
    "modern_teal",
]

ContentDensity = Literal["concise", "balanced"]

SlideLayoutType = Literal[
    "title",
    "agenda",
    "bullets",
    "two_column",
    "table",
    "chart",
    "key_takeaway",
    "references",
]

ChartType = Literal["bar", "column", "line", "pie"]


class ChartSeries(BaseModel):
    name: str
    values: list[float] = Field(default_factory=list)


class SlideContent(BaseModel):
    subtitle: str | None = None
    bullets: list[str] = Field(default_factory=list)
    left_column: list[str] = Field(default_factory=list)
    right_column: list[str] = Field(default_factory=list)
    table_headers: list[str] = Field(default_factory=list)
    table_rows: list[list[str]] = Field(default_factory=list)
    chart_type: ChartType | None = None
    chart_categories: list[str] = Field(default_factory=list)
    chart_series: list[ChartSeries] = Field(default_factory=list)
    takeaway_highlight: str | None = None
    references: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _coerce_llm_fields(cls, raw: Any) -> Any:
        if not isinstance(raw, dict):
            return raw
        data = dict(raw)
        list_fields = (
            "bullets",
            "left_column",
            "right_column",
            "table_headers",
            "table_rows",
            "chart_categories",
            "chart_series",
            "references",
        )
        for field_name in list_fields:
            if data.get(field_name) is None:
                data[field_name] = []
        if isinstance(data.get("table_rows"), list):
            data["table_rows"] = [
                [str(cell) for cell in row] if isinstance(row, list) else [str(row)]
                for row in data["table_rows"]
            ]
        ct = data.get("chart_type")
        if ct not in ("bar", "column", "line", "pie"):
            data["chart_type"] = None
        return data


class GeneratePresentationRequest(BaseModel):
    draft_id: str | None = None
    title: str | None = Field(default=None, max_length=255)
    presentation_type: PresentationType = "coursework_defense"
    language: Literal["uk", "en"] | None = None
    theme: PresentationTheme = "classic_navy"
    content_density: ContentDensity = "concise"
    target_slide_count: int = Field(default=10, ge=6, le=20)
    include_speaker_notes: bool = True
    include_citations: bool = True
    include_tables_and_charts: bool = True
    custom_instructions: str | None = Field(default=None, max_length=2000)


class GeneratePresentationFromPaperRequest(GeneratePresentationRequest):
    draft_id: str = Field(..., min_length=1)


class PresentationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    theme: PresentationTheme | None = None
    language: Literal["uk", "en"] | None = None
    content_density: ContentDensity | None = None


class SlideCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    layout_type: SlideLayoutType = "bullets"
    content: SlideContent = Field(default_factory=SlideContent)
    speaker_notes: str = ""
    mapped_source_ids: list[str] = Field(default_factory=list)


class SlideUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    layout_type: SlideLayoutType | None = None
    content: SlideContent | None = None
    speaker_notes: str | None = None
    mapped_source_ids: list[str] | None = None


class SlideReorderRequest(BaseModel):
    slide_ids: list[str] = Field(..., min_length=1)


class SlideRegenerateRequest(BaseModel):
    instruction: str = Field(..., min_length=2, max_length=1500)


class PresentationSlideRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    presentation_id: str
    slide_order: int
    layout_type: SlideLayoutType
    title: str
    content: SlideContent
    speaker_notes: str
    mapped_source_ids: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    updated_at: datetime


class PresentationSummary(BaseModel):
    id: str
    project_id: str
    draft_id: str | None = None
    title: str
    presentation_type: PresentationType
    language: str
    theme: PresentationTheme
    content_density: ContentDensity
    target_slide_count: int
    include_speaker_notes: bool
    include_citations: bool
    status: str
    slide_count: int = 0
    created_at: datetime
    updated_at: datetime


class PresentationDetail(PresentationSummary):
    slides: list[PresentationSlideRead] = Field(default_factory=list)
    model_used: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    was_condensed: bool = False
    flagged_source_ids: list[str] = Field(default_factory=list)
