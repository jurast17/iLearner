from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.project import Project
from app.models.source import ProjectSource
from app.models.university_profile import UniversityProfile
from app.schemas.requirements import UniversityRules
from app.schemas.research import (
    AuthorSchema,
    FormattedBibliographyResponse,
    ProjectSourceCreate,
    ProjectSourceRead,
    ProjectSourceUpdate,
    ResearchSearchRequest,
    ResearchSearchResponse,
    SourceCandidate,
    VerifyDoiRequest,
)
from app.services.citation_service import CitationStyleKey, format_project_bibliography
from app.services.research_service import (
    build_csl_json,
    normalize_doi,
    search_academic_sources,
    verify_doi_metadata,
)
from app.services.rule_engine import filter_candidates
from app.utils.errors import AppError

router = APIRouter(prefix="/projects/{project_id}", tags=["research-and-citations"])


def _get_project_or_404(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise AppError("Project not found.", code="project_not_found", status_code=404)
    return project


def _to_source_read(src: ProjectSource) -> ProjectSourceRead:
    authors = [AuthorSchema.model_validate(a) for a in (src.authors_json or [])]
    return ProjectSourceRead(
        id=src.id,
        project_id=src.project_id,
        doi=src.doi,
        openalex_id=src.openalex_id,
        title=src.title,
        authors=authors,
        publication_year=src.publication_year,
        venue=src.venue,
        language=src.language,
        source_type=src.source_type,
        url=src.url,
        abstract=src.abstract,
        is_verified=src.is_verified,
        verification_source=src.verification_source,
        peer_review_status=src.peer_review_status,
        csl_json=src.csl_json or {},
        user_notes=src.user_notes,
        created_at=src.created_at,
    )


@router.post("/research/search", response_model=ResearchSearchResponse)
async def search_project_research(
    project_id: str,
    payload: ResearchSearchRequest,
    db: Session = Depends(get_db),
) -> ResearchSearchResponse:
    """Search OpenAlex and Crossref and apply deterministic profile/manual filtering."""
    project = _get_project_or_404(db, project_id)

    profile: UniversityProfile | None = None
    rules: UniversityRules | None = None
    if payload.apply_profile_rules and project.university_profile_id:
        profile = db.get(UniversityProfile, project.university_profile_id)
        if profile is not None:
            rules = UniversityRules.model_validate(profile.rules_json or {})

    raw_candidates, expanded_queries, notices = await search_academic_sources(
        db,
        query=payload.query,
        expand_queries=payload.expand_queries,
        max_results=payload.max_results,
    )

    kept, filtered_out_count, breakdown = filter_candidates(
        raw_candidates,
        rules,
        min_year=payload.min_year,
        max_year=payload.max_year,
        allowed_languages_override=payload.languages,
        source_types_override=payload.source_types,
    )

    return ResearchSearchResponse(
        query=payload.query,
        expanded_queries=expanded_queries,
        results=kept[: payload.max_results],
        filtered_out_count=filtered_out_count,
        filter_breakdown=breakdown,
        applied_profile_name=profile.name if profile else None,
        provider_notices=notices,
    )


@router.post("/sources/verify-doi", response_model=SourceCandidate)
async def verify_project_doi(
    project_id: str,
    payload: VerifyDoiRequest,
    db: Session = Depends(get_db),
) -> SourceCandidate:
    """Resolve and verify a DOI against Crossref and OpenAlex."""
    _get_project_or_404(db, project_id)
    return await verify_doi_metadata(db, payload.doi)


@router.get("/sources", response_model=list[ProjectSourceRead])
def list_project_sources(project_id: str, db: Session = Depends(get_db)) -> list[ProjectSourceRead]:
    """List saved sources for a project."""
    _get_project_or_404(db, project_id)
    rows = db.execute(
        select(ProjectSource)
        .where(ProjectSource.project_id == project_id)
        .order_by(ProjectSource.created_at.desc())
    ).scalars().all()
    return [_to_source_read(row) for row in rows]


@router.post("/sources", response_model=ProjectSourceRead, status_code=status.HTTP_201_CREATED)
def create_project_source(
    project_id: str,
    payload: ProjectSourceCreate,
    db: Session = Depends(get_db),
) -> ProjectSourceRead:
    """Save a verified API source or manually entered source to a project."""
    project = _get_project_or_404(db, project_id)
    norm_doi = normalize_doi(payload.doi)

    if norm_doi:
        existing = db.execute(
            select(ProjectSource).where(
                ProjectSource.project_id == project_id,
                ProjectSource.doi == norm_doi,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return _to_source_read(existing)

    # Anti-fabrication guardrail: manual sources cannot self-assert verified or peer-reviewed status
    is_verified = payload.is_verified if payload.verification_source in ("openalex", "crossref") else False
    peer_review_status = (
        payload.peer_review_status
        if payload.verification_source in ("openalex", "crossref")
        else ("not_applicable" if payload.source_type == "webpage" else "unverified")
    )

    csl_json = dict(payload.csl_json or {})
    if not csl_json:
        csl_json = build_csl_json(
            item_id=norm_doi or payload.openalex_id or payload.title[:40],
            title=payload.title.strip(),
            authors=payload.authors,
            publication_year=payload.publication_year,
            venue=payload.venue,
            doi=norm_doi,
            url=payload.url,
            language=payload.language,
            source_type=payload.source_type,
        )

    now = datetime.now(timezone.utc)
    row = ProjectSource(
        project_id=project_id,
        doi=norm_doi,
        openalex_id=payload.openalex_id,
        title=payload.title.strip(),
        authors_json=[a.model_dump() for a in payload.authors],
        publication_year=payload.publication_year,
        venue=payload.venue.strip() if payload.venue else None,
        language=payload.language.strip().lower() if payload.language else None,
        source_type=payload.source_type,
        url=payload.url.strip() if payload.url else None,
        abstract=payload.abstract.strip() if payload.abstract else None,
        is_verified=is_verified,
        verification_source=payload.verification_source,
        peer_review_status=peer_review_status,
        csl_json=csl_json,
        user_notes=payload.user_notes.strip() if payload.user_notes else None,
        created_at=now,
    )
    project.updated_at = now
    db.add(row)
    db.commit()
    db.refresh(row)
    return _to_source_read(row)


@router.patch("/sources/{source_id}", response_model=ProjectSourceRead)
def update_project_source(
    project_id: str,
    source_id: str,
    payload: ProjectSourceUpdate,
    db: Session = Depends(get_db),
) -> ProjectSourceRead:
    """Update notes or minor editable fields for a saved project source."""
    _get_project_or_404(db, project_id)
    row = db.execute(
        select(ProjectSource).where(
            ProjectSource.id == source_id,
            ProjectSource.project_id == project_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("Source not found.", code="source_not_found", status_code=404)

    updates = payload.model_dump(exclude_unset=True)
    if "user_notes" in updates:
        row.user_notes = updates["user_notes"].strip() if updates["user_notes"] else None
    if "language" in updates:
        row.language = updates["language"].strip().lower() if updates["language"] else None
    if "venue" in updates:
        row.venue = updates["venue"].strip() if updates["venue"] else None

    db.commit()
    db.refresh(row)
    return _to_source_read(row)


@router.delete("/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project_source(
    project_id: str,
    source_id: str,
    db: Session = Depends(get_db),
) -> Response:
    """Remove a saved source from a project."""
    project = _get_project_or_404(db, project_id)
    row = db.execute(
        select(ProjectSource).where(
            ProjectSource.id == source_id,
            ProjectSource.project_id == project_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("Source not found.", code="source_not_found", status_code=404)
    project.updated_at = datetime.now(timezone.utc)
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/citations/format", response_model=FormattedBibliographyResponse)
def format_citations(
    project_id: str,
    style: CitationStyleKey = Query(default="dstu-8302-2015"),
    db: Session = Depends(get_db),
) -> FormattedBibliographyResponse:
    """Dynamically format all saved project sources in the requested CSL citation style."""
    _get_project_or_404(db, project_id)
    rows = db.execute(
        select(ProjectSource)
        .where(ProjectSource.project_id == project_id)
        .order_by(ProjectSource.created_at.asc())
    ).scalars().all()
    return format_project_bibliography(list(rows), style=style)
