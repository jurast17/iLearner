from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.document import ProjectDocument
from app.models.project import Project
from app.models.university_profile import UniversityProfile
from app.schemas.project import ProjectRead
from app.schemas.requirements import (
    AttachProjectProfileRequest,
    ConfidenceEntry,
    ParsedRequirementsDraft,
    ParseRequirementsRequest,
    UniversityProfileCreate,
    UniversityProfileRead,
    UniversityProfileUpdate,
    UniversityRules,
)
from app.api.projects import _build_project_read
from app.services.requirements_service import parse_guideline_document
from app.utils.errors import AppError

router = APIRouter(tags=["university-profiles"])


def _to_profile_read(profile: UniversityProfile) -> UniversityProfileRead:
    rules = UniversityRules.model_validate(profile.rules_json or {})
    confidence_raw = profile.confidence_map_json or {}
    confidence = {
        k: ConfidenceEntry.model_validate(v)
        for k, v in confidence_raw.items()
    }
    return UniversityProfileRead(
        id=profile.id,
        name=profile.name,
        institution=profile.institution,
        academic_mode=profile.academic_mode,
        source_document_id=profile.source_document_id,
        rules=rules,
        confidence_map=confidence,
        is_reusable_template=profile.is_reusable_template,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


def _get_project_or_404(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise AppError("Project not found.", code="project_not_found", status_code=404)
    return project


@router.post("/projects/{project_id}/parse-requirements", response_model=ParsedRequirementsDraft)
async def parse_project_requirements(
    project_id: str,
    payload: ParseRequirementsRequest,
    db: Session = Depends(get_db),
) -> ParsedRequirementsDraft:
    """Extract structured formatting and source rules from a project's uploaded guideline document."""
    project = _get_project_or_404(db, project_id)
    doc = db.execute(
        select(ProjectDocument).where(
            ProjectDocument.id == payload.project_document_id,
            ProjectDocument.project_id == project_id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise AppError("Guideline document not found in this project.", code="document_not_found", status_code=404)
    return await parse_guideline_document(db, project, doc)


@router.get("/profiles", response_model=list[UniversityProfileRead])
def list_profiles(db: Session = Depends(get_db)) -> list[UniversityProfileRead]:
    """List reusable university profiles ordered by most recently updated."""
    profiles = db.execute(
        select(UniversityProfile).order_by(UniversityProfile.updated_at.desc())
    ).scalars().all()
    return [_to_profile_read(p) for p in profiles]


@router.post("/profiles", response_model=UniversityProfileRead, status_code=status.HTTP_201_CREATED)
def create_profile(
    payload: UniversityProfileCreate,
    db: Session = Depends(get_db),
) -> UniversityProfileRead:
    """Save a reviewed University Profile and optionally attach it to a project."""
    now = datetime.now(timezone.utc)
    if payload.source_document_id:
        doc = db.get(ProjectDocument, payload.source_document_id)
        if doc is None:
            raise AppError("Source document not found.", code="document_not_found", status_code=404)

    profile = UniversityProfile(
        name=payload.name.strip(),
        institution=payload.institution.strip() if payload.institution else None,
        academic_mode=payload.academic_mode,
        source_document_id=payload.source_document_id,
        rules_json=payload.rules.model_dump(mode="json"),
        confidence_map_json={k: v.model_dump(mode="json") for k, v in payload.confidence_map.items()},
        is_reusable_template=payload.is_reusable_template,
        created_at=now,
        updated_at=now,
    )
    db.add(profile)
    db.flush()

    if payload.attach_to_project_id:
        project = _get_project_or_404(db, payload.attach_to_project_id)
        project.university_profile_id = profile.id
        project.updated_at = now

    db.commit()
    db.refresh(profile)
    return _to_profile_read(profile)


@router.patch("/profiles/{profile_id}", response_model=UniversityProfileRead)
def update_profile(
    profile_id: str,
    payload: UniversityProfileUpdate,
    db: Session = Depends(get_db),
) -> UniversityProfileRead:
    """Update an existing University Profile."""
    profile = db.get(UniversityProfile, profile_id)
    if profile is None:
        raise AppError("University profile not found.", code="profile_not_found", status_code=404)

    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] is not None:
        profile.name = updates["name"].strip()
    if "institution" in updates:
        profile.institution = updates["institution"].strip() if updates["institution"] else None
    if "academic_mode" in updates and updates["academic_mode"] is not None:
        profile.academic_mode = updates["academic_mode"]
    if payload.rules is not None:
        profile.rules_json = payload.rules.model_dump(mode="json")
    if payload.confidence_map is not None:
        profile.confidence_map_json = {k: v.model_dump(mode="json") for k, v in payload.confidence_map.items()}
    if "is_reusable_template" in updates and updates["is_reusable_template"] is not None:
        profile.is_reusable_template = updates["is_reusable_template"]

    profile.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(profile)
    return _to_profile_read(profile)


@router.delete("/profiles/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile(profile_id: str, db: Session = Depends(get_db)) -> Response:
    """Delete a University Profile (projects referencing it fall back to NULL)."""
    profile = db.get(UniversityProfile, profile_id)
    if profile is None:
        raise AppError("University profile not found.", code="profile_not_found", status_code=404)
    db.delete(profile)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/projects/{project_id}/profile", response_model=ProjectRead)
def attach_project_profile(
    project_id: str,
    payload: AttachProjectProfileRequest,
    db: Session = Depends(get_db),
) -> ProjectRead:
    """Attach or detach a reusable University Profile on a project."""
    project = _get_project_or_404(db, project_id)
    if payload.university_profile_id is not None:
        profile = db.get(UniversityProfile, payload.university_profile_id)
        if profile is None:
            raise AppError("University profile not found.", code="profile_not_found", status_code=404)
    project.university_profile_id = payload.university_profile_id
    project.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(project)
    return _build_project_read(db, project)
