import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.chat import ChatMessage
    from app.models.document import ProjectDocument
    from app.models.presentation import Presentation
    from app.models.source import ProjectSource
    from app.models.university_profile import UniversityProfile
    from app.models.verification import VerificationReport
    from app.models.writing import WritingDraft


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    """Academic project workspace holding documents, sources, profile, and chat context."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    academic_mode: Mapped[str] = mapped_column(String(50), nullable=False, default="general")
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="uk")
    university_profile_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("university_profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    university_profile: Mapped["UniversityProfile | None"] = relationship(back_populates="projects")
    documents: Mapped[list["ProjectDocument"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    chat_messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    sources: Mapped[list["ProjectSource"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    writing_drafts: Mapped[list["WritingDraft"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    verification_reports: Mapped[list["VerificationReport"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    presentations: Mapped[list["Presentation"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
