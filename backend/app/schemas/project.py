from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.chat import ChatMessageRead

AcademicMode = Literal["coursework", "essay", "scientific_paper", "report", "general"]


class ProjectCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    academic_mode: AcademicMode = "general"
    language: str = Field(default="uk", min_length=2, max_length=16)


class ProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    academic_mode: AcademicMode | None = None
    language: str | None = Field(default=None, min_length=2, max_length=16)


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    description: str | None
    academic_mode: str
    language: str
    university_profile_id: str | None = None
    created_at: datetime
    updated_at: datetime
    document_count: int = 0
    message_count: int = 0
    source_count: int = 0


class ProjectDetail(ProjectRead):
    recent_messages: list[ChatMessageRead] = Field(default_factory=list)
