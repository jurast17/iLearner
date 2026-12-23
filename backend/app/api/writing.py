import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models.project import Project
from app.models.source import ProjectSource
from app.models.writing import AgentRun, DraftSection, SectionVersion, WritingDraft
from app.schemas.writing import (
    AgentRunRead,
    CitationViolation,
    DocxExportRequest,
    DraftCitationCheckResponse,
    DraftCreate,
    DraftSectionRead,
    EvaluatorIssue,
    EvaluatorOutput,
    MaverickOutput,
    MaverickSuggestion,
    OutlineUpdateRequest,
    SectionPipelineRequest,
    SectionReviewResponse,
    SectionReviseRequest,
    SectionUpdateRequest,
    SectionVersionRead,
    WritingDraftDetail,
    WritingDraftSummary,
)
from app.services.agent_orchestrator import (
    audit_draft_citations,
    build_performer_messages,
    count_words,
    create_section_version,
    generate_draft_outline,
    run_section_review,
)
from app.services.ai_service import (
    map_litellm_error,
    resolve_model_for_role,
    stream_generate,
)
from app.services.citation_service import validate_section_citations
from app.services.docx_export_service import export_draft_to_docx
from app.utils.errors import AppError

logger = logging.getLogger("ilearner.writing")
router = APIRouter(tags=["writing-studio"])


def _sse_event(event_name: str, payload: dict[str, object]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _get_project_or_404(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise AppError("Project not found.", code="project_not_found", status_code=404)
    return project


def _get_draft_or_404(db: Session, draft_id: str) -> WritingDraft:
    draft = db.get(WritingDraft, draft_id)
    if draft is None:
        raise AppError("Writing draft not found.", code="draft_not_found", status_code=404)
    return draft


def _get_section_or_404(db: Session, section_id: str) -> DraftSection:
    section = db.get(DraftSection, section_id)
    if section is None:
        raise AppError("Draft section not found.", code="section_not_found", status_code=404)
    return section


def _to_section_read(sec: DraftSection) -> DraftSectionRead:
    return DraftSectionRead(
        id=sec.id,
        draft_id=sec.draft_id,
        section_order=sec.section_order,
        heading=sec.heading,
        level=sec.level,
        instructions=sec.instructions,
        target_words=sec.target_words,
        mapped_source_ids=list(sec.mapped_source_ids_json or []),
        content_markdown=sec.content_markdown,
        word_count=sec.word_count,
        current_cycle=sec.current_cycle,
        status=sec.status,
        updated_at=sec.updated_at,
    )


def _to_draft_summary(db: Session, draft: WritingDraft) -> WritingDraftSummary:
    sections = list(
        db.execute(
            select(DraftSection)
            .where(DraftSection.draft_id == draft.id)
            .order_by(DraftSection.section_order.asc())
        )
        .scalars()
        .all()
    )
    return WritingDraftSummary(
        id=draft.id,
        project_id=draft.project_id,
        title=draft.title,
        writing_mode=draft.writing_mode,
        citation_style=draft.citation_style,
        status=draft.status,
        max_revision_cycles=draft.max_revision_cycles,
        section_count=len(sections),
        total_words=sum(s.word_count for s in sections),
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )


def _to_draft_detail(db: Session, draft: WritingDraft) -> WritingDraftDetail:
    sections = list(
        db.execute(
            select(DraftSection)
            .where(DraftSection.draft_id == draft.id)
            .order_by(DraftSection.section_order.asc())
        )
        .scalars()
        .all()
    )
    runs = list(
        db.execute(
            select(AgentRun)
            .where(AgentRun.draft_id == draft.id)
            .order_by(AgentRun.created_at.desc())
        )
        .scalars()
        .all()
    )
    return WritingDraftDetail(
        id=draft.id,
        project_id=draft.project_id,
        title=draft.title,
        writing_mode=draft.writing_mode,
        citation_style=draft.citation_style,
        status=draft.status,
        max_revision_cycles=draft.max_revision_cycles,
        section_count=len(sections),
        total_words=sum(s.word_count for s in sections),
        created_at=draft.created_at,
        updated_at=draft.updated_at,
        outline_json=draft.outline_json or {},
        sections=[_to_section_read(s) for s in sections],
        agent_runs=[AgentRunRead.model_validate(r) for r in runs],
    )


@router.get("/projects/{project_id}/drafts", response_model=list[WritingDraftSummary])
def list_project_drafts(project_id: str, db: Session = Depends(get_db)) -> list[WritingDraftSummary]:
    """List writing drafts belonging to a project."""
    _get_project_or_404(db, project_id)
    drafts = list(
        db.execute(
            select(WritingDraft)
            .where(WritingDraft.project_id == project_id)
            .order_by(WritingDraft.updated_at.desc())
        )
        .scalars()
        .all()
    )
    return [_to_draft_summary(db, d) for d in drafts]


@router.post("/projects/{project_id}/drafts", response_model=WritingDraftDetail, status_code=status.HTTP_201_CREATED)
def create_project_draft(
    project_id: str,
    payload: DraftCreate,
    db: Session = Depends(get_db),
) -> WritingDraftDetail:
    """Initialize a new academic writing draft."""
    project = _get_project_or_404(db, project_id)
    now = datetime.now(timezone.utc)
    draft = WritingDraft(
        project_id=project.id,
        title=payload.title.strip(),
        writing_mode=payload.writing_mode,
        citation_style=payload.citation_style,
        outline_json={"sections": []},
        status="outline",
        max_revision_cycles=payload.max_revision_cycles,
        created_at=now,
        updated_at=now,
    )
    project.updated_at = now
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return _to_draft_detail(db, draft)


@router.get("/drafts/{draft_id}", response_model=WritingDraftDetail)
def get_draft_detail(draft_id: str, db: Session = Depends(get_db)) -> WritingDraftDetail:
    """Retrieve draft aggregate with ordered sections and agent telemetry."""
    draft = _get_draft_or_404(db, draft_id)
    return _to_draft_detail(db, draft)


@router.delete("/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(draft_id: str, db: Session = Depends(get_db)) -> Response:
    """Delete a writing draft and cascade-delete sections, versions, and agent runs."""
    draft = _get_draft_or_404(db, draft_id)
    db.delete(draft)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/drafts/{draft_id}/outline/generate", response_model=WritingDraftDetail)
async def generate_outline(draft_id: str, db: Session = Depends(get_db)) -> WritingDraftDetail:
    """Generate a mode-aware, profile-compliant outline with mapped verified sources."""
    draft = _get_draft_or_404(db, draft_id)
    try:
        updated = await generate_draft_outline(db, draft)
    except AppError:
        raise
    except Exception as exc:
        code, msg = map_litellm_error(exc)
        raise AppError(msg, code=code, status_code=502) from exc
    return _to_draft_detail(db, updated)


@router.put("/drafts/{draft_id}/outline", response_model=WritingDraftDetail)
def update_outline(
    draft_id: str,
    payload: OutlineUpdateRequest,
    db: Session = Depends(get_db),
) -> WritingDraftDetail:
    """Save structural edits, target words, ordering, and source mappings on an outline."""
    draft = _get_draft_or_404(db, draft_id)
    now = datetime.now(timezone.utc)
    if payload.title is not None:
        draft.title = payload.title.strip()
    if payload.citation_style is not None:
        draft.citation_style = payload.citation_style

    valid_source_ids = {
        row.id
        for row in db.execute(
            select(ProjectSource).where(ProjectSource.project_id == draft.project_id)
        )
        .scalars()
        .all()
    }

    existing_by_id = {
        sec.id: sec
        for sec in db.execute(select(DraftSection).where(DraftSection.draft_id == draft.id))
        .scalars()
        .all()
    }
    retained_ids: set[str] = set()
    outline_items: list[dict[str, object]] = []

    for idx, item in enumerate(payload.sections, start=1):
        safe_sources = [sid for sid in item.mapped_source_ids if sid in valid_source_ids]
        if item.id and item.id in existing_by_id:
            sec = existing_by_id[item.id]
            sec.section_order = idx
            sec.heading = item.heading.strip()
            sec.level = item.level
            sec.instructions = item.instructions.strip() if item.instructions else None
            sec.target_words = item.target_words
            sec.mapped_source_ids_json = safe_sources
            sec.updated_at = now
            retained_ids.add(sec.id)
        else:
            sec = DraftSection(
                draft_id=draft.id,
                section_order=idx,
                heading=item.heading.strip(),
                level=item.level,
                instructions=item.instructions.strip() if item.instructions else None,
                target_words=item.target_words,
                mapped_source_ids_json=safe_sources,
                content_markdown="",
                word_count=0,
                current_cycle=0,
                status="pending",
                updated_at=now,
            )
            db.add(sec)
        outline_items.append(
            {
                "section_order": idx,
                "heading": sec.heading,
                "level": sec.level,
                "target_words": sec.target_words,
                "mapped_source_ids": safe_sources,
            }
        )

    for sec_id, old_sec in existing_by_id.items():
        if sec_id not in retained_ids:
            db.delete(old_sec)

    draft.outline_json = {"sections": outline_items}
    draft.updated_at = now
    db.commit()
    db.refresh(draft)
    return _to_draft_detail(db, draft)


def _persist_performer_result(
    db: Session,
    *,
    draft_id: str,
    section_id: str,
    full_text: str,
    cycle_number: int,
    created_by: str,
    change_summary: str,
    model_used: str,
    prompt_tokens: int,
    completion_tokens: int,
    estimated_cost_usd: float,
) -> tuple[DraftSection, list[CitationViolation]]:
    now = datetime.now(timezone.utc)
    section = db.get(DraftSection, section_id)
    draft = db.get(WritingDraft, draft_id)
    assert section is not None and draft is not None

    section.content_markdown = full_text
    section.word_count = count_words(full_text)
    section.current_cycle = cycle_number
    section.updated_at = now
    draft.status = "drafting"
    draft.updated_at = now

    create_section_version(
        db,
        section,
        full_text,
        created_by=created_by,
        change_summary=change_summary,
    )

    run = AgentRun(
        draft_id=draft.id,
        section_id=section.id,
        agent_role="writing",
        cycle_number=cycle_number,
        model_used=model_used,
        structured_output_json=None,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_usd=estimated_cost_usd,
        created_at=now,
    )
    db.add(run)

    valid_ids = {
        s.id
        for s in db.execute(
            select(ProjectSource).where(ProjectSource.project_id == draft.project_id)
        )
        .scalars()
        .all()
    }
    _cited, raw_violations = validate_section_citations(
        full_text,
        valid_ids,
        section_id=section.id,
        section_heading=section.heading,
    )
    violations = [CitationViolation(**v) for v in raw_violations]
    section.status = "drafted" if not violations else "needs_revision"

    db.commit()
    db.refresh(section)
    return section, violations


@router.post("/sections/{section_id}/draft/stream")
async def stream_section_draft(
    section_id: str,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream initial Performer draft for a section over SSE and save snapshot."""
    section = _get_section_or_404(db, section_id)
    draft = _get_draft_or_404(db, section.draft_id)
    config = resolve_model_for_role(db, "writing")
    messages = build_performer_messages(db, draft, section, mode="draft")

    async def event_generator() -> AsyncIterator[str]:
        yield _sse_event(
            "meta",
            {
                "section_id": section.id,
                "draft_id": draft.id,
                "agent_role": "writing",
                "model_used": config.model_name,
                "cycle_number": 0,
            },
        )
        chunks: list[str] = []
        prompt_tokens = 0
        completion_tokens = 0
        cost = 0.0
        try:
            async for item in stream_generate(messages=messages, config=config):
                if item["type"] == "delta":
                    delta = str(item["content"])
                    chunks.append(delta)
                    yield _sse_event("delta", {"content": delta})
                elif item["type"] == "usage":
                    prompt_tokens = int(item.get("prompt_tokens", 0) or 0)
                    completion_tokens = int(item.get("completion_tokens", 0) or 0)
                    cost = float(item.get("estimated_cost_usd", 0.0) or 0.0)

            full_text = "".join(chunks).strip()
            with SessionLocal() as persist_db:
                updated_sec, violations = _persist_performer_result(
                    persist_db,
                    draft_id=draft.id,
                    section_id=section.id,
                    full_text=full_text,
                    cycle_number=0,
                    created_by="performer",
                    change_summary="Initial Performer draft (Cycle 0)",
                    model_used=config.model_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    estimated_cost_usd=cost,
                )
                yield _sse_event(
                    "citation_check",
                    {
                        "is_valid": len(violations) == 0,
                        "violations": [v.model_dump() for v in violations],
                    },
                )
                yield _sse_event(
                    "done",
                    {
                        "section": _to_section_read(updated_sec).model_dump(mode="json"),
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "estimated_cost_usd": cost,
                    },
                )
        except Exception as exc:
            code, detail = map_litellm_error(exc)
            logger.warning("Draft stream failed for section %s: %s", section.id, detail)
            yield _sse_event("error", {"code": code, "detail": detail})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/sections/{section_id}/review", response_model=SectionReviewResponse)
async def review_section(section_id: str, db: Session = Depends(get_db)) -> SectionReviewResponse:
    """Execute concurrent Evaluator and Maverick review for a section."""
    section = _get_section_or_404(db, section_id)
    draft = _get_draft_or_404(db, section.draft_id)
    if not (section.content_markdown or "").strip():
        raise AppError("Section is empty; draft content before running review.", code="empty_section", status_code=400)
    try:
        return await run_section_review(db, draft, section)
    except AppError:
        raise
    except Exception as exc:
        code, detail = map_litellm_error(exc)
        raise AppError(detail, code=code, status_code=502) from exc


def _resolve_selected_critique(
    db: Session,
    section_id: str,
    issue_ids: list[str],
    suggestion_ids: list[str],
) -> tuple[list[EvaluatorIssue], list[MaverickSuggestion]]:
    latest_eval = db.execute(
        select(AgentRun)
        .where(AgentRun.section_id == section_id, AgentRun.agent_role == "evaluation")
        .order_by(AgentRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    latest_mav = db.execute(
        select(AgentRun)
        .where(AgentRun.section_id == section_id, AgentRun.agent_role == "creative")
        .order_by(AgentRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    issues: list[EvaluatorIssue] = []
    if latest_eval and latest_eval.structured_output_json:
        parsed_eval = EvaluatorOutput.model_validate(latest_eval.structured_output_json)
        if issue_ids:
            wanted = set(issue_ids)
            issues = [i for i in parsed_eval.issues if i.id in wanted]
        else:
            issues = parsed_eval.issues

    suggestions: list[MaverickSuggestion] = []
    if latest_mav and latest_mav.structured_output_json and suggestion_ids:
        parsed_mav = MaverickOutput.model_validate(latest_mav.structured_output_json)
        wanted_sugg = set(suggestion_ids)
        suggestions = [s for s in parsed_mav.suggestions if s.id in wanted_sugg]

    return issues, suggestions


@router.post("/sections/{section_id}/revise/stream")
async def stream_section_revision(
    section_id: str,
    payload: SectionReviseRequest,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream targeted Performer revision addressing selected Evaluator/Maverick items."""
    section = _get_section_or_404(db, section_id)
    draft = _get_draft_or_404(db, section.draft_id)
    if not (section.content_markdown or "").strip():
        raise AppError("Cannot revise an empty section.", code="empty_section", status_code=400)

    next_cycle = min(section.current_cycle + 1, max(1, draft.max_revision_cycles))
    config = resolve_model_for_role(db, "writing")
    issues, suggestions = _resolve_selected_critique(
        db, section.id, payload.issue_ids, payload.suggestion_ids
    )
    messages = build_performer_messages(
        db,
        draft,
        section,
        mode="revise",
        selected_issues=issues,
        selected_suggestions=suggestions,
        user_guidance=payload.user_guidance,
    )

    async def event_generator() -> AsyncIterator[str]:
        yield _sse_event(
            "meta",
            {
                "section_id": section.id,
                "draft_id": draft.id,
                "agent_role": "writing",
                "model_used": config.model_name,
                "cycle_number": next_cycle,
            },
        )
        chunks: list[str] = []
        prompt_tokens = 0
        completion_tokens = 0
        cost = 0.0
        try:
            async for item in stream_generate(messages=messages, config=config):
                if item["type"] == "delta":
                    delta = str(item["content"])
                    chunks.append(delta)
                    yield _sse_event("delta", {"content": delta})
                elif item["type"] == "usage":
                    prompt_tokens = int(item.get("prompt_tokens", 0) or 0)
                    completion_tokens = int(item.get("completion_tokens", 0) or 0)
                    cost = float(item.get("estimated_cost_usd", 0.0) or 0.0)

            full_text = "".join(chunks).strip()
            with SessionLocal() as persist_db:
                updated_sec, violations = _persist_performer_result(
                    persist_db,
                    draft_id=draft.id,
                    section_id=section.id,
                    full_text=full_text,
                    cycle_number=next_cycle,
                    created_by="performer",
                    change_summary=f"Targeted Performer revision (Cycle {next_cycle})",
                    model_used=config.model_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    estimated_cost_usd=cost,
                )
                yield _sse_event(
                    "citation_check",
                    {
                        "is_valid": len(violations) == 0,
                        "violations": [v.model_dump() for v in violations],
                    },
                )
                yield _sse_event(
                    "done",
                    {
                        "section": _to_section_read(updated_sec).model_dump(mode="json"),
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "estimated_cost_usd": cost,
                    },
                )
        except Exception as exc:
            code, detail = map_litellm_error(exc)
            yield _sse_event("error", {"code": code, "detail": detail})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/sections/{section_id}/run-pipeline/stream")
async def stream_section_pipeline(
    section_id: str,
    payload: SectionPipelineRequest | None = None,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Run bounded Performer -> (Evaluator + Maverick) -> Revision pipeline capped at <=2 cycles."""
    section = _get_section_or_404(db, section_id)
    draft = _get_draft_or_404(db, section.draft_id)
    writing_config = resolve_model_for_role(db, "writing")
    requested_max = payload.max_cycles if payload and payload.max_cycles is not None else draft.max_revision_cycles
    max_cycles = max(0, min(requested_max, 2))
    initial_messages = build_performer_messages(db, draft, section, mode="draft")

    async def event_generator() -> AsyncIterator[str]:
        total_prompt = 0
        total_completion = 0
        total_cost = 0.0
        try:
            # Cycle 0: Initial Performer draft
            yield _sse_event("stage", {"stage": "drafting", "cycle": 0, "model_used": writing_config.model_name})
            chunks: list[str] = []
            pt = 0
            ct = 0
            cost = 0.0
            async for item in stream_generate(messages=initial_messages, config=writing_config):
                if item["type"] == "delta":
                    delta = str(item["content"])
                    chunks.append(delta)
                    yield _sse_event("delta", {"content": delta, "cycle": 0})
                elif item["type"] == "usage":
                    pt = int(item.get("prompt_tokens", 0) or 0)
                    ct = int(item.get("completion_tokens", 0) or 0)
                    cost = float(item.get("estimated_cost_usd", 0.0) or 0.0)
            total_prompt += pt
            total_completion += ct
            total_cost += cost

            with SessionLocal() as db_sess:
                sec_obj, violations = _persist_performer_result(
                    db_sess,
                    draft_id=draft.id,
                    section_id=section.id,
                    full_text="".join(chunks).strip(),
                    cycle_number=0,
                    created_by="performer",
                    change_summary="Pipeline Cycle 0 draft",
                    model_used=writing_config.model_name,
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    estimated_cost_usd=cost,
                )
            yield _sse_event(
                "citation_check",
                {"cycle": 0, "is_valid": len(violations) == 0, "violations": [v.model_dump() for v in violations]},
            )

            # Bounded Review + Revision loop (strictly capped at max_cycles <= 2)
            for cycle in range(1, max_cycles + 1):
                yield _sse_event("stage", {"stage": "reviewing", "cycle": cycle - 1})
                with SessionLocal() as db_sess:
                    d_obj = _get_draft_or_404(db_sess, draft.id)
                    s_obj = _get_section_or_404(db_sess, section.id)
                    review_res = await run_section_review(db_sess, d_obj, s_obj, cycle_number=cycle - 1)
                for r in review_res.agent_runs:
                    total_prompt += r.prompt_tokens
                    total_completion += r.completion_tokens
                    total_cost += r.estimated_cost_usd
                yield _sse_event("review", review_res.model_dump(mode="json"))

                if not review_res.evaluator.revision_required:
                    break

                yield _sse_event("stage", {"stage": "revising", "cycle": cycle, "model_used": writing_config.model_name})
                with SessionLocal() as db_sess:
                    d_obj = _get_draft_or_404(db_sess, draft.id)
                    s_obj = _get_section_or_404(db_sess, section.id)
                    revise_msgs = build_performer_messages(
                        db_sess,
                        d_obj,
                        s_obj,
                        mode="revise",
                        selected_issues=review_res.evaluator.issues,
                    )

                rev_chunks: list[str] = []
                rpt = 0
                rct = 0
                rcost = 0.0
                async for item in stream_generate(messages=revise_msgs, config=writing_config):
                    if item["type"] == "delta":
                        delta = str(item["content"])
                        rev_chunks.append(delta)
                        yield _sse_event("delta", {"content": delta, "cycle": cycle})
                    elif item["type"] == "usage":
                        rpt = int(item.get("prompt_tokens", 0) or 0)
                        rct = int(item.get("completion_tokens", 0) or 0)
                        rcost = float(item.get("estimated_cost_usd", 0.0) or 0.0)
                total_prompt += rpt
                total_completion += rct
                total_cost += rcost

                with SessionLocal() as db_sess:
                    sec_obj, violations = _persist_performer_result(
                        db_sess,
                        draft_id=draft.id,
                        section_id=section.id,
                        full_text="".join(rev_chunks).strip(),
                        cycle_number=cycle,
                        created_by="performer",
                        change_summary=f"Pipeline Revision Cycle {cycle}",
                        model_used=writing_config.model_name,
                        prompt_tokens=rpt,
                        completion_tokens=rct,
                        estimated_cost_usd=rcost,
                    )
                yield _sse_event(
                    "citation_check",
                    {"cycle": cycle, "is_valid": len(violations) == 0, "violations": [v.model_dump() for v in violations]},
                )

                # Final validation pass after the last revision cycle
                if cycle == max_cycles:
                    yield _sse_event("stage", {"stage": "final_review", "cycle": cycle})
                    with SessionLocal() as db_sess:
                        d_obj = _get_draft_or_404(db_sess, draft.id)
                        s_obj = _get_section_or_404(db_sess, section.id)
                        final_review = await run_section_review(db_sess, d_obj, s_obj, cycle_number=cycle)
                    for r in final_review.agent_runs:
                        total_prompt += r.prompt_tokens
                        total_completion += r.completion_tokens
                        total_cost += r.estimated_cost_usd
                    yield _sse_event("review", final_review.model_dump(mode="json"))

            with SessionLocal() as db_sess:
                final_sec = _get_section_or_404(db_sess, section.id)
                yield _sse_event(
                    "done",
                    {
                        "section": _to_section_read(final_sec).model_dump(mode="json"),
                        "cycles_completed": final_sec.current_cycle,
                        "max_revision_cycles": max_cycles,
                        "prompt_tokens": total_prompt,
                        "completion_tokens": total_completion,
                        "estimated_cost_usd": round(total_cost, 6),
                    },
                )
        except Exception as exc:
            code, detail = map_litellm_error(exc)
            yield _sse_event("error", {"code": code, "detail": detail})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.patch("/sections/{section_id}", response_model=DraftSectionRead)
def update_section_content(
    section_id: str,
    payload: SectionUpdateRequest,
    db: Session = Depends(get_db),
) -> DraftSectionRead:
    """Save manual user edits to a section and record a version snapshot."""
    section = _get_section_or_404(db, section_id)
    draft = _get_draft_or_404(db, section.draft_id)
    now = datetime.now(timezone.utc)

    section.content_markdown = payload.content_markdown
    section.word_count = count_words(payload.content_markdown)
    if payload.status is not None:
        section.status = payload.status
    elif section.status == "pending" and section.word_count > 0:
        section.status = "drafted"
    section.updated_at = now
    draft.updated_at = now

    create_section_version(
        db,
        section,
        payload.content_markdown,
        created_by="user",
        change_summary=payload.change_summary or "Manual edit",
    )
    db.commit()
    db.refresh(section)
    return _to_section_read(section)


@router.get("/sections/{section_id}/versions", response_model=list[SectionVersionRead])
def list_section_versions(section_id: str, db: Session = Depends(get_db)) -> list[SectionVersionRead]:
    """List saved snapshots for a section ordered newest first."""
    _get_section_or_404(db, section_id)
    versions = list(
        db.execute(
            select(SectionVersion)
            .where(SectionVersion.section_id == section_id)
            .order_by(SectionVersion.version_number.desc())
        )
        .scalars()
        .all()
    )
    return [SectionVersionRead.model_validate(v) for v in versions]


@router.post("/sections/{section_id}/versions/{version_id}/restore", response_model=DraftSectionRead)
def restore_section_version(
    section_id: str,
    version_id: str,
    db: Session = Depends(get_db),
) -> DraftSectionRead:
    """Restore section content from a snapshot and record a rollback version."""
    section = _get_section_or_404(db, section_id)
    draft = _get_draft_or_404(db, section.draft_id)
    target = db.execute(
        select(SectionVersion).where(
            SectionVersion.id == version_id,
            SectionVersion.section_id == section_id,
        )
    ).scalar_one_or_none()
    if target is None:
        raise AppError("Section version not found.", code="version_not_found", status_code=404)

    now = datetime.now(timezone.utc)
    section.content_markdown = target.content_markdown
    section.word_count = count_words(target.content_markdown)
    section.status = "drafted"
    section.updated_at = now
    draft.updated_at = now

    create_section_version(
        db,
        section,
        target.content_markdown,
        created_by="user",
        change_summary=f"Restored from v{target.version_number}",
    )
    db.commit()
    db.refresh(section)
    return _to_section_read(section)


@router.get("/drafts/{draft_id}/citation-check", response_model=DraftCitationCheckResponse)
def check_draft_citations(draft_id: str, db: Session = Depends(get_db)) -> DraftCitationCheckResponse:
    """Audit all [@source_id] citations across a draft against verified project sources."""
    draft = _get_draft_or_404(db, draft_id)
    return audit_draft_citations(db, draft)


@router.post("/drafts/{draft_id}/export/docx")
def export_docx(
    draft_id: str,
    payload: DocxExportRequest | None = None,
    db: Session = Depends(get_db),
) -> Response:
    """Export the draft to a styled Word (.docx) document with resolved citations and bibliography."""
    draft = _get_draft_or_404(db, draft_id)
    req = payload or DocxExportRequest()
    docx_bytes, filename, _archive_path = export_draft_to_docx(
        db,
        draft,
        citation_style=req.citation_style,
        include_all_sources=req.include_all_sources,
    )
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
