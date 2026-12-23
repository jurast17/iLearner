from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.chat import ChatMessage
from app.models.document import ProjectDocument
from app.models.project import Project
from app.models.source import ProjectSource
from app.schemas.chat import ChatMessageRead
from app.schemas.project import ProjectCreate, ProjectDetail, ProjectRead, ProjectUpdate
from app.services.backup_service import (
    MAX_ARCHIVE_BYTES,
    export_project_bundle_zip,
    import_project_bundle_zip,
)
from app.services.file_service import delete_project_storage
from app.utils.errors import AppError

router = APIRouter(prefix="/projects", tags=["projects"])


def _get_project_or_404(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise AppError("Project not found.", code="project_not_found", status_code=404)
    return project


def _build_project_read(db: Session, project: Project) -> ProjectRead:
    doc_count = db.scalar(
        select(func.count(ProjectDocument.id)).where(ProjectDocument.project_id == project.id)
    ) or 0
    msg_count = db.scalar(
        select(func.count(ChatMessage.id)).where(ChatMessage.project_id == project.id)
    ) or 0
    source_count = db.scalar(
        select(func.count(ProjectSource.id)).where(ProjectSource.project_id == project.id)
    ) or 0
    return ProjectRead(
        id=project.id,
        title=project.title,
        description=project.description,
        academic_mode=project.academic_mode,
        language=project.language,
        university_profile_id=project.university_profile_id,
        created_at=project.created_at,
        updated_at=project.updated_at,
        document_count=int(doc_count),
        message_count=int(msg_count),
        source_count=int(source_count),
    )


@router.get("", response_model=list[ProjectRead])
def list_projects(db: Session = Depends(get_db)) -> list[ProjectRead]:
    """List all local projects ordered by most recently updated."""
    projects = db.execute(select(Project).order_by(Project.updated_at.desc())).scalars().all()
    if not projects:
        return []

    doc_counts = dict(
        db.execute(
            select(ProjectDocument.project_id, func.count(ProjectDocument.id)).group_by(ProjectDocument.project_id)
        ).all()
    )
    msg_counts = dict(
        db.execute(
            select(ChatMessage.project_id, func.count(ChatMessage.id)).group_by(ChatMessage.project_id)
        ).all()
    )
    source_counts = dict(
        db.execute(
            select(ProjectSource.project_id, func.count(ProjectSource.id)).group_by(ProjectSource.project_id)
        ).all()
    )

    return [
        ProjectRead(
            id=p.id,
            title=p.title,
            description=p.description,
            academic_mode=p.academic_mode,
            language=p.language,
            university_profile_id=p.university_profile_id,
            created_at=p.created_at,
            updated_at=p.updated_at,
            document_count=int(doc_counts.get(p.id, 0)),
            message_count=int(msg_counts.get(p.id, 0)),
            source_count=int(source_counts.get(p.id, 0)),
        )
        for p in projects
    ]


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)) -> ProjectRead:
    """Create a new local academic project workspace."""
    now = datetime.now(timezone.utc)
    project = Project(
        title=payload.title.strip(),
        description=payload.description.strip() if payload.description else None,
        academic_mode=payload.academic_mode,
        language=payload.language.strip(),
        created_at=now,
        updated_at=now,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return _build_project_read(db, project)


@router.post("/import-bundle", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def import_project_bundle(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> ProjectRead:
    """Import a portable .ilearner.zip bundle as a brand-new local project."""
    raw = await file.read()
    if not raw:
        raise AppError("Uploaded project bundle is empty.", code="empty_file", status_code=400)
    if len(raw) > MAX_ARCHIVE_BYTES:
        raise AppError("Uploaded project bundle exceeds size limit.", code="file_too_large", status_code=413)
    project = import_project_bundle_zip(db, raw)
    return _build_project_read(db, project)


@router.post("/{project_id}/export-bundle")
def export_project_bundle(
    project_id: str,
    db: Session = Depends(get_db),
) -> Response:
    """Export one project (profile, files, sources, drafts, diagnostics, slides) with zero API keys."""
    project = _get_project_or_404(db, project_id)
    zip_bytes, filename = export_project_bundle_zip(db, project)
    ascii_fallback = filename.encode("ascii", "ignore").decode("ascii") or "project.ilearner.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quote(filename)}'
        },
    )


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str, db: Session = Depends(get_db)) -> ProjectDetail:
    """Retrieve project metadata, document/message counts, and recent messages."""
    project = _get_project_or_404(db, project_id)
    summary = _build_project_read(db, project)
    recent_desc = db.execute(
        select(ChatMessage)
        .where(ChatMessage.project_id == project_id)
        .order_by(ChatMessage.created_at.desc())
        .limit(10)
    ).scalars().all()
    recent_messages = [ChatMessageRead.model_validate(m) for m in reversed(recent_desc)]
    return ProjectDetail(**summary.model_dump(), recent_messages=recent_messages)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(project_id: str, payload: ProjectUpdate, db: Session = Depends(get_db)) -> ProjectRead:
    """Update project title, description, academic mode, or language."""
    project = _get_project_or_404(db, project_id)
    updates = payload.model_dump(exclude_unset=True)
    if "title" in updates and updates["title"] is not None:
        project.title = updates["title"].strip()
    if "description" in updates:
        project.description = updates["description"].strip() if updates["description"] else None
    if "academic_mode" in updates and updates["academic_mode"] is not None:
        project.academic_mode = updates["academic_mode"]
    if "language" in updates and updates["language"] is not None:
        project.language = updates["language"].strip()
    project.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(project)
    return _build_project_read(db, project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, db: Session = Depends(get_db)) -> Response:
    """Delete project, cascade-delete DB records, and purge local uploaded files."""
    project = _get_project_or_404(db, project_id)
    db.delete(project)
    db.commit()
    delete_project_storage(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
