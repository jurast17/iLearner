from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.presentation import Presentation, PresentationSlide
from app.models.project import Project
from app.schemas.presentation import (
    GeneratePresentationFromPaperRequest,
    GeneratePresentationRequest,
    PresentationDetail,
    PresentationSlideRead,
    PresentationSummary,
    PresentationUpdateRequest,
    SlideCreateRequest,
    SlideRegenerateRequest,
    SlideReorderRequest,
    SlideUpdateRequest,
)
from app.services.ai_service import map_litellm_error
from app.services.pptx_export_service import export_presentation_to_pptx
from app.services.presentation_service import (
    create_manual_slide,
    generate_presentation,
    generate_presentation_from_paper,
    regenerate_single_slide,
    to_presentation_detail,
    to_presentation_summary,
    to_slide_read,
    update_slide_record,
)
from app.utils.errors import AppError

router = APIRouter(tags=["presentation-studio"])


def _get_project_or_404(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise AppError("Project not found.", code="project_not_found", status_code=404)
    return project


def _get_presentation_or_404(db: Session, presentation_id: str) -> Presentation:
    pres = db.get(Presentation, presentation_id)
    if pres is None:
        raise AppError("Presentation not found.", code="presentation_not_found", status_code=404)
    return pres


def _get_slide_or_404(db: Session, slide_id: str) -> PresentationSlide:
    slide = db.get(PresentationSlide, slide_id)
    if slide is None:
        raise AppError("Presentation slide not found.", code="slide_not_found", status_code=404)
    return slide


@router.get("/projects/{project_id}/presentations", response_model=list[PresentationSummary])
def list_presentations(
    project_id: str,
    db: Session = Depends(get_db),
) -> list[PresentationSummary]:
    """List presentation decks belonging to a project."""
    _get_project_or_404(db, project_id)
    decks = list(
        db.execute(
            select(Presentation)
            .where(Presentation.project_id == project_id)
            .order_by(Presentation.updated_at.desc())
        )
        .scalars()
        .all()
    )
    return [to_presentation_summary(db, d) for d in decks]


@router.post(
    "/projects/{project_id}/presentations/generate",
    response_model=PresentationDetail,
    status_code=status.HTTP_201_CREATED,
)
async def create_generated_presentation(
    project_id: str,
    payload: GeneratePresentationRequest,
    db: Session = Depends(get_db),
) -> PresentationDetail:
    """Generate a structured slide deck from an existing draft or project context."""
    project = _get_project_or_404(db, project_id)
    try:
        pres, telemetry = await generate_presentation(db, project, payload)
    except AppError:
        raise
    except Exception as exc:
        code, msg = map_litellm_error(exc)
        raise AppError(msg, code=code, status_code=502) from exc
    return to_presentation_detail(db, pres, telemetry=telemetry)


@router.post(
    "/projects/{project_id}/presentations/generate-from-paper",
    response_model=PresentationDetail,
    status_code=status.HTTP_201_CREATED,
)
async def create_presentation_from_paper(
    project_id: str,
    payload: GeneratePresentationFromPaperRequest,
    db: Session = Depends(get_db),
) -> PresentationDetail:
    """Synthesize a presentation deck specifically from a drafted in-app paper."""
    project = _get_project_or_404(db, project_id)
    try:
        pres, telemetry = await generate_presentation_from_paper(db, project, payload)
    except AppError:
        raise
    except Exception as exc:
        code, msg = map_litellm_error(exc)
        raise AppError(msg, code=code, status_code=502) from exc
    return to_presentation_detail(db, pres, telemetry=telemetry)


@router.get("/presentations/{presentation_id}", response_model=PresentationDetail)
def get_presentation_detail(
    presentation_id: str,
    db: Session = Depends(get_db),
) -> PresentationDetail:
    """Fetch presentation metadata and ordered slides."""
    pres = _get_presentation_or_404(db, presentation_id)
    return to_presentation_detail(db, pres)


@router.patch("/presentations/{presentation_id}", response_model=PresentationDetail)
def update_presentation(
    presentation_id: str,
    payload: PresentationUpdateRequest,
    db: Session = Depends(get_db),
) -> PresentationDetail:
    """Update deck title, theme, language, or density without regenerating content."""
    pres = _get_presentation_or_404(db, presentation_id)
    if payload.title is not None:
        pres.title = payload.title.strip()
    if payload.theme is not None:
        pres.theme = payload.theme
    if payload.language is not None:
        pres.language = payload.language
    if payload.content_density is not None:
        pres.content_density = payload.content_density
    pres.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(pres)
    return to_presentation_detail(db, pres)


@router.delete("/presentations/{presentation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_presentation(
    presentation_id: str,
    db: Session = Depends(get_db),
) -> Response:
    """Delete a presentation deck and cascade-delete all slides."""
    pres = _get_presentation_or_404(db, presentation_id)
    db.delete(pres)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/presentations/{presentation_id}/slides/reorder", response_model=PresentationDetail)
def reorder_presentation_slides(
    presentation_id: str,
    payload: SlideReorderRequest,
    db: Session = Depends(get_db),
) -> PresentationDetail:
    """Persist a new slide_order sequence for slides in a deck."""
    pres = _get_presentation_or_404(db, presentation_id)
    slides = list(
        db.execute(
            select(PresentationSlide).where(PresentationSlide.presentation_id == pres.id)
        )
        .scalars()
        .all()
    )
    by_id = {s.id: s for s in slides}
    seen: set[str] = set()
    order_idx = 1
    for sid in payload.slide_ids:
        if sid in by_id and sid not in seen:
            by_id[sid].slide_order = order_idx
            seen.add(sid)
            order_idx += 1
    for slide in slides:
        if slide.id not in seen:
            slide.slide_order = order_idx
            order_idx += 1
    pres.updated_at = datetime.now(timezone.utc)
    db.commit()
    return to_presentation_detail(db, pres)


@router.post(
    "/presentations/{presentation_id}/slides",
    response_model=PresentationSlideRead,
    status_code=status.HTTP_201_CREATED,
)
def add_presentation_slide(
    presentation_id: str,
    payload: SlideCreateRequest,
    db: Session = Depends(get_db),
) -> PresentationSlideRead:
    """Append a manually created slide to a presentation."""
    pres = _get_presentation_or_404(db, presentation_id)
    slide = create_manual_slide(db, pres, payload)
    return to_slide_read(slide)


@router.patch("/slides/{slide_id}", response_model=PresentationSlideRead)
def patch_presentation_slide(
    slide_id: str,
    payload: SlideUpdateRequest,
    db: Session = Depends(get_db),
) -> PresentationSlideRead:
    """Update slide content/layout/notes and re-run guardrail validation."""
    slide = _get_slide_or_404(db, slide_id)
    pres = _get_presentation_or_404(db, slide.presentation_id)
    updated = update_slide_record(db, pres, slide, payload)
    return to_slide_read(updated)


@router.post("/slides/{slide_id}/regenerate", response_model=PresentationSlideRead)
async def regenerate_presentation_slide(
    slide_id: str,
    payload: SlideRegenerateRequest,
    db: Session = Depends(get_db),
) -> PresentationSlideRead:
    """Regenerate a single slide via LLM with custom instructions."""
    slide = _get_slide_or_404(db, slide_id)
    pres = _get_presentation_or_404(db, slide.presentation_id)
    try:
        updated = await regenerate_single_slide(db, pres, slide, payload.instruction)
    except AppError:
        raise
    except Exception as exc:
        code, msg = map_litellm_error(exc)
        raise AppError(msg, code=code, status_code=502) from exc
    return to_slide_read(updated)


@router.delete("/slides/{slide_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_presentation_slide(
    slide_id: str,
    db: Session = Depends(get_db),
) -> Response:
    """Delete a slide and re-index remaining slide_order values."""
    slide = _get_slide_or_404(db, slide_id)
    pres = _get_presentation_or_404(db, slide.presentation_id)
    db.delete(slide)
    db.flush()

    remaining = list(
        db.execute(
            select(PresentationSlide)
            .where(PresentationSlide.presentation_id == pres.id)
            .order_by(PresentationSlide.slide_order.asc())
        )
        .scalars()
        .all()
    )
    for idx, item in enumerate(remaining, start=1):
        item.slide_order = idx
    pres.updated_at = datetime.now(timezone.utc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/presentations/{presentation_id}/export/pptx")
def export_pptx_endpoint(
    presentation_id: str,
    db: Session = Depends(get_db),
) -> Response:
    """Compile and stream an editable 16:9 PowerPoint (.pptx) binary."""
    pres = _get_presentation_or_404(db, presentation_id)
    pptx_bytes, filename = export_presentation_to_pptx(db, pres)
    ascii_fallback = filename.encode("ascii", "ignore").decode("ascii") or "ilearner_deck.pptx"
    disposition = f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quote(filename)}'
    return Response(
        content=pptx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": disposition},
    )
