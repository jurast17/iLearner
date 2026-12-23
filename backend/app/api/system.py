from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.system import RestoreBackupResponse, SystemDiagnosticsResponse
from app.services.backup_service import (
    MAX_ARCHIVE_BYTES,
    create_full_backup_zip,
    get_system_diagnostics,
    restore_full_backup_zip,
)
from app.utils.errors import AppError

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/diagnostics", response_model=SystemDiagnosticsResponse)
def system_diagnostics(db: Session = Depends(get_db)) -> SystemDiagnosticsResponse:
    """Return local app diagnostics, database/storage sizes, and table record counts."""
    return get_system_diagnostics(db)


@router.post("/backup")
def download_full_backup(
    include_encrypted_keys: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> Response:
    """Export a consistent hot-backup ZIP of SQLite DB and uploads directory."""
    zip_bytes, filename = create_full_backup_zip(
        db, include_encrypted_keys=include_encrypted_keys
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/restore", response_model=RestoreBackupResponse)
async def restore_backup(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> RestoreBackupResponse:
    """Validate and restore SQLite DB + uploads from a backup ZIP archive."""
    raw = await file.read()
    if not raw:
        raise AppError("Uploaded backup file is empty.", code="empty_file", status_code=400)
    if len(raw) > MAX_ARCHIVE_BYTES:
        raise AppError("Backup file exceeds maximum archive limit.", code="file_too_large", status_code=413)
    return restore_full_backup_zip(db, raw)
