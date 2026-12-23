from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user_profile import UserProfile
from app.schemas.user_profile import UserProfileRead, UserProfileUpdate

router = APIRouter(prefix="/profile", tags=["user-profile"])


def _get_or_create_default_profile(db: Session) -> UserProfile:
    profile = db.get(UserProfile, "default")
    if profile is None:
        profile = UserProfile(
            id="default",
            display_name="",
            institution="",
            faculty_group="",
            default_academic_language="uk",
            default_citation_style="dstu-8302-2015",
            avatar_initials="",
            avatar_color="aqua",
            updated_at=datetime.now(timezone.utc),
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


@router.get("", response_model=UserProfileRead)
def get_local_user_profile(db: Session = Depends(get_db)) -> UserProfileRead:
    """Return the local student profile and academic defaults."""
    profile = _get_or_create_default_profile(db)
    return UserProfileRead.model_validate(profile)


@router.put("", response_model=UserProfileRead)
def update_local_user_profile(
    payload: UserProfileUpdate,
    db: Session = Depends(get_db),
) -> UserProfileRead:
    """Create or update the local student profile and academic defaults."""
    profile = _get_or_create_default_profile(db)
    profile.display_name = payload.display_name.strip()
    profile.institution = payload.institution.strip()
    profile.faculty_group = payload.faculty_group.strip()
    profile.default_academic_language = payload.default_academic_language
    profile.default_citation_style = payload.default_citation_style
    profile.avatar_initials = payload.avatar_initials.strip().upper()[:4]
    profile.avatar_color = payload.avatar_color
    profile.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(profile)
    return UserProfileRead.model_validate(profile)
