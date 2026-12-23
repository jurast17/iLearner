from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.document import ProjectDocument
from app.models.project import Project
from app.schemas.document import DocumentDetail, DocumentRead
from app.services.file_service import (
    delete_stored_file,
    extract_text_from_bytes,
    read_and_validate_upload,
    save_uploaded_file,
)
from app.utils.errors import AppError

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["documents"])


def _get_project_or_404(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise AppError("Project not found.", code="project_not_found", status_code=404)
    return project


def _to_document_read(doc: ProjectDocument) -> DocumentRead:
    text = doc.extracted_text or ""
    preview = text[:300] + ("..." if len(text) > 300 else "")
    return DocumentRead(
        id=doc.id,
        project_id=doc.project_id,
        original_filename=doc.original_filename,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        text_length=len(text),
        text_preview=preview,
        uploaded_at=doc.uploaded_at,
    )


@router.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def upload_document(
    project_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> DocumentRead:
    """Upload PDF/DOCX/TXT, persist securely to disk, and extract text into SQLite."""
    project = _get_project_or_404(db, project_id)
    original_name, file_type, data = await read_and_validate_upload(file)
    try:
        extracted_text = extract_text_from_bytes(file_type, data)
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            f"Failed to parse {file_type.upper()} document: {exc}",
            code="document_parse_error",
            status_code=400,
        ) from exc

    stored_filename = save_uploaded_file(project_id, file_type, data)
    now = datetime.now(timezone.utc)
    doc = ProjectDocument(
        project_id=project_id,
        original_filename=original_name,
        stored_filename=stored_filename,
        file_type=file_type,
        file_size_bytes=len(data),
        extracted_text=extracted_text,
        uploaded_at=now,
    )
    project.updated_at = now
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return _to_document_read(doc)


@router.get("", response_model=list[DocumentRead])
def list_documents(project_id: str, db: Session = Depends(get_db)) -> list[DocumentRead]:
    """List all documents uploaded to a project."""
    _get_project_or_404(db, project_id)
    docs = db.execute(
        select(ProjectDocument)
        .where(ProjectDocument.project_id == project_id)
        .order_by(ProjectDocument.uploaded_at.desc())
    ).scalars().all()
    return [_to_document_read(doc) for doc in docs]


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(project_id: str, doc_id: str, db: Session = Depends(get_db)) -> DocumentDetail:
    """Retrieve document metadata and full extracted text."""
    _get_project_or_404(db, project_id)
    doc = db.execute(
        select(ProjectDocument).where(
            ProjectDocument.id == doc_id,
            ProjectDocument.project_id == project_id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise AppError("Document not found.", code="document_not_found", status_code=404)
    base = _to_document_read(doc)
    return DocumentDetail(**base.model_dump(), extracted_text=doc.extracted_text)


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(project_id: str, doc_id: str, db: Session = Depends(get_db)) -> Response:
    """Delete document record and remove original file from local storage."""
    project = _get_project_or_404(db, project_id)
    doc = db.execute(
        select(ProjectDocument).where(
            ProjectDocument.id == doc_id,
            ProjectDocument.project_id == project_id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise AppError("Document not found.", code="document_not_found", status_code=404)

    stored_filename = doc.stored_filename
    project.updated_at = datetime.now(timezone.utc)
    db.delete(doc)
    db.commit()
    delete_stored_file(project_id, stored_filename)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
