import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.writing import WritingDraft


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Presentation(Base):
    """Academic presentation deck generated from a project draft or context."""

    __tablename__ = "presentations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    draft_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("writing_drafts.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    presentation_type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="coursework_defense"
    )
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="uk")
    theme: Mapped[str] = mapped_column(String(50), nullable=False, default="classic_navy")
    content_density: Mapped[str] = mapped_column(String(30), nullable=False, default="concise")
    target_slide_count: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    include_speaker_notes: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    include_citations: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    project: Mapped["Project"] = relationship(back_populates="presentations")
    draft: Mapped["WritingDraft | None"] = relationship()
    slides: Mapped[list["PresentationSlide"]] = relationship(
        back_populates="presentation",
        order_by="PresentationSlide.slide_order",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PresentationSlide(Base):
    """Individual editable slide inside a Presentation deck."""

    __tablename__ = "presentation_slides"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    presentation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("presentations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slide_order: Mapped[int] = mapped_column(Integer, nullable=False)
    layout_type: Mapped[str] = mapped_column(String(50), nullable=False, default="bullets")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    speaker_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    mapped_source_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    presentation: Mapped["Presentation"] = relationship(back_populates="slides")
