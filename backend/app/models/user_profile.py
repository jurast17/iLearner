from datetime import datetime, timezone

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserProfile(Base):
    """Singleton local student identity and academic defaults (100% local SQLite)."""

    __tablename__ = "user_profile"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default="default")
    display_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    institution: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    faculty_group: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    default_academic_language: Mapped[str] = mapped_column(String(10), nullable=False, default="uk")
    default_citation_style: Mapped[str] = mapped_column(
        String(50), nullable=False, default="dstu-8302-2015"
    )
    avatar_initials: Mapped[str] = mapped_column(String(4), nullable=False, default="")
    avatar_color: Mapped[str] = mapped_column(String(24), nullable=False, default="aqua")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
