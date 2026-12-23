from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.verification import VerificationReport
from app.models.writing import WritingDraft
from app.schemas.verification import (
    VerificationReportRead,
    VerificationReportSummary,
    VerifyDraftRequest,
)
from app.services.verification_service import (
    run_draft_verification,
    to_report_read,
    to_report_summary,
)
from app.utils.errors import AppError

router = APIRouter(tags=["verification-diagnostics"])


@router.post("/drafts/{draft_id}/verify", response_model=VerificationReportRead, status_code=status.HTTP_201_CREATED)
async def verify_draft(
    draft_id: str,
    payload: VerifyDraftRequest | None = None,
    db: Session = Depends(get_db),
) -> VerificationReportRead:
    """Run full or selective 4-layer verification diagnostics on a draft and persist a report."""
    draft = db.get(WritingDraft, draft_id)
    if draft is None:
        raise AppError("Writing draft not found.", code="draft_not_found", status_code=404)
    report = await run_draft_verification(db, draft, payload or VerifyDraftRequest())
    return to_report_read(report)


@router.get("/drafts/{draft_id}/verification-reports", response_model=list[VerificationReportSummary])
def list_verification_reports(
    draft_id: str,
    db: Session = Depends(get_db),
) -> list[VerificationReportSummary]:
    """List saved verification diagnostic reports for a draft."""
    draft = db.get(WritingDraft, draft_id)
    if draft is None:
        raise AppError("Writing draft not found.", code="draft_not_found", status_code=404)
    reports = list(
        db.execute(
            select(VerificationReport)
            .where(VerificationReport.draft_id == draft_id)
            .order_by(VerificationReport.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [to_report_summary(r) for r in reports]


@router.get("/verification-reports/{report_id}", response_model=VerificationReportRead)
def get_verification_report(
    report_id: str,
    db: Session = Depends(get_db),
) -> VerificationReportRead:
    """Retrieve full details of a saved verification report."""
    report = db.get(VerificationReport, report_id)
    if report is None:
        raise AppError("Verification report not found.", code="verification_report_not_found", status_code=404)
    return to_report_read(report)


@router.delete("/verification-reports/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_verification_report(
    report_id: str,
    db: Session = Depends(get_db),
) -> Response:
    """Delete a saved verification report."""
    report = db.get(VerificationReport, report_id)
    if report is None:
        raise AppError("Verification report not found.", code="verification_report_not_found", status_code=404)
    db.delete(report)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
