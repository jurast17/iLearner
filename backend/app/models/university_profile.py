import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.project import Project


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UniversityProfile(Base):
    """Reusable parsed university formatting and source restriction profile."""

    __tablename__ = "university_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    institution: Mapped[str | None] = mapped_column(String(255), nullable=True)
    academic_mode: Mapped[str] = mapped_column(String(50), nullable=False, default="general")
    source_document_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("project_documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    rules_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    confidence_map_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    is_reusable_template: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    projects: Mapped[list["Project"]] = relationship(back_populates="university_profile")
