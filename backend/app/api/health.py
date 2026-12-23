from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db

router = APIRouter(tags=["system"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, str]:
    """Verify backend health and SQLite connectivity."""
    settings = get_settings()
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "database": "connected",
        "version": settings.app_version,
    }
