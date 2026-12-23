import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.document import ProjectDocument
from app.models.project import Project
from app.models.source import ProjectSource
from app.models.university_profile import UniversityProfile
from app.models.writing import AgentRun, DraftSection, SectionVersion, WritingDraft
from app.schemas.requirements import UniversityRules
from app.schemas.writing import (
    AgentRunRead,
    CitationViolation,
    DraftCitationCheckResponse,
    EvaluatorIssue,
    EvaluatorOutput,
    MaverickOutput,
    MaverickSuggestion,
    SectionReviewResponse,
)
from app.services.ai_service import (
    generate_structured,
    resolve_model_for_role,
)
from app.services.citation_service import extract_cited_source_ids, validate_section_citations

logger = logging.getLogger("ilearner.orchestrator")


class _OutlineSectionLLM(BaseModel):
    heading: str
    level: int = Field(default=1, ge=1, le=3)
    instructions: str = ""
    target_words: int = Field(default=400, ge=50, le=10000)
    mapped_source_ids: list[str] = Field(default_factory=list)


class _OutlineLLMOutput(BaseModel):
    sections: list[_OutlineSectionLLM] = Field(default_factory=list)


WRITING_MODE_DIRECTIVES: dict[str, str] = {
    "coursework": "Formal academic Ukrainian/English register for coursework (курсова робота). Ground every factual or theoretical claim in verified [@source_id] citations. Avoid generic AI filler phrases.",
    "scientific_paper": "Rigorous peer-reviewed research paper style. Emphasize methodology, empirical evidence, and precise [@source_id] citations.",
    "essay": "Analytical academic essay with clear thesis, logical flow, balanced counterarguments, and grounded [@source_id] citations.",
    "report": "Structured analytical report (звіт / реферат) with concise synthesis, objective evidence, and accurate [@source_id] citations.",
    "general_assignment": "Clear, structured university assignment prose grounded in provided documents and [@source_id] sources.",
    "creative_writing": "Engaging, original academic-creative prose with relaxed citation density; still avoid fabricating nonexistent [@source_id] references.",
}


def count_words(text: str) -> int:
    return len([tok for tok in (text or "").split() if tok.strip()])


def create_section_version(
    db: Session,
    section: DraftSection,
    content_markdown: str,
    *,
    created_by: str,
    change_summary: str | None = None,
) -> SectionVersion:
    max_num = (
        db.scalar(
            select(func.max(SectionVersion.version_number)).where(
                SectionVersion.section_id == section.id
            )
        )
        or 0
    )
    version = SectionVersion(
        section_id=section.id,
        version_number=int(max_num) + 1,
        content_markdown=content_markdown,
        change_summary=change_summary,
        created_by=created_by,
        created_at=datetime.now(timezone.utc),
    )
    db.add(version)
    db.flush()
    return version


def _load_project_context(
    db: Session,
    project: Project,
) -> tuple[UniversityRules | None, str | None, list[ProjectSource], list[ProjectDocument]]:
    rules: UniversityRules | None = None
    profile_name: str | None = None
    if project.university_profile_id:
        profile = db.get(UniversityProfile, project.university_profile_id)
        if profile is not None:
            profile_name = profile.name
            rules = UniversityRules.model_validate(profile.rules_json or {})

    sources = list(
        db.execute(
            select(ProjectSource)
            .where(ProjectSource.project_id == project.id)
            .order_by(ProjectSource.created_at.asc())
        )
        .scalars()
        .all()
    )
    documents = list(
        db.execute(
            select(ProjectDocument)
            .where(ProjectDocument.project_id == project.id)
            .order_by(ProjectDocument.uploaded_at.asc())
        )
        .scalars()
        .all()
    )
    return rules, profile_name, sources, documents


def _format_sources_for_prompt(sources: list[ProjectSource], *, compact: bool = False) -> str:
    if not sources:
        return "No verified project sources saved yet."
    lines: list[str] = []
    for src in sources:
        authors = ", ".join(
            str(a.get("family") or a.get("literal") or "").strip()
            for a in (src.authors_json or [])[:4]
        )
        line = (
            f"- Token: [@{src.id}] | Title: {src.title} | Authors: {authors or 'Unknown'} "
            f"| Year: {src.publication_year or 'n.d.'} | Venue: {src.venue or 'N/A'} "
            f"| DOI: {src.doi or 'N/A'} | Lang: {src.language or 'N/A'}"
        )
        if not compact:
            if src.abstract:
                line += f"\n  Abstract: {src.abstract[:600]}"
            if src.user_notes:
                line += f"\n  Notes: {src.user_notes[:300]}"
        lines.append(line)
    return "\n".join(lines)


def audit_draft_citations(db: Session, draft: WritingDraft) -> DraftCitationCheckResponse:
    """Validate all [@source_id] tokens across every section of a draft."""
    sources = list(
        db.execute(
            select(ProjectSource)
            .where(ProjectSource.project_id == draft.project_id)
            .order_by(ProjectSource.created_at.asc())
        )
        .scalars()
        .all()
    )
    valid_ids = {s.id for s in sources}
    sections = list(
        db.execute(
            select(DraftSection)
            .where(DraftSection.draft_id == draft.id)
            .order_by(DraftSection.section_order.asc())
        )
        .scalars()
        .all()
    )

    all_violations: list[CitationViolation] = []
    for sec in sections:
        _cited, raw_violations = validate_section_citations(
            sec.content_markdown,
            valid_ids,
            section_id=sec.id,
            section_heading=sec.heading,
        )
        all_violations.extend(CitationViolation(**v) for v in raw_violations)

    cited_ids = extract_cited_source_ids([sec.content_markdown for sec in sections], valid_ids)
    cited_set = set(cited_ids)
    unutilized = [s.id for s in sources if s.id not in cited_set]

    return DraftCitationCheckResponse(
        draft_id=draft.id,
        is_export_ready=len(all_violations) == 0,
        valid_cited_source_ids=cited_ids,
        unutilized_source_ids=unutilized,
        violations=all_violations,
    )


async def generate_draft_outline(db: Session, draft: WritingDraft) -> WritingDraft:
    """Invoke the writing agent to generate a profile-compliant outline with source mappings."""
    project = db.get(Project, draft.project_id)
    assert project is not None

    rules, profile_name, sources, documents = _load_project_context(db, project)
    valid_source_ids = {s.id for s in sources}
    config = resolve_model_for_role(db, "writing")

    doc_summary = "\n".join(
        f"- {d.original_filename}: {(d.extracted_text or '')[:600]}"
        for d in documents[:5]
    ) or "No uploaded reference documents."

    rules_summary = "No University Profile attached."
    if rules is not None:
        rules_summary = (
            f"Profile: {profile_name}\n"
            f"Required Structure: {rules.document_structure}\n"
            f"Length Limits (pages): {rules.length_limits.min_pages}-{rules.length_limits.max_pages}\n"
            f"Allowed Languages: {rules.language_restrictions.allowed_languages}\n"
            f"Submission Notes: {rules.submission_notes or 'None'}"
        )

    system_prompt = (
        "You are the Performer academic architect. Build a structured hierarchical outline for the user's draft.\n"
        "Rules:\n"
        "1. Respect the active writing mode and University Profile document_structure if specified.\n"
        "2. Assign realistic target_words per section aligned with length_limits (approx 300 words per page).\n"
        "3. In mapped_source_ids, include ONLY exact UUID strings from the provided project sources list (never invent IDs).\n"
        '4. Return a valid JSON object matching this structure: {"sections": [{"heading": "...", "level": 1, "instructions": "...", "target_words": 400, "mapped_source_ids": ["uuid"]}]}.'
    )
    user_prompt = (
        f"Draft Title: {draft.title}\n"
        f"Writing Mode: {draft.writing_mode}\n"
        f"Working Language: {project.language}\n"
        f"Project Description: {project.description or 'N/A'}\n\n"
        f"University Profile:\n{rules_summary}\n\n"
        f"Uploaded Documents:\n{doc_summary}\n\n"
        f"Verified Project Sources:\n{_format_sources_for_prompt(sources, compact=True)}"
    )

    extracted, meta = await generate_structured(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        config=config,
        schema_model=_OutlineLLMOutput,
    )

    # Delete existing sections cleanly before creating regenerated outline
    existing_sections = list(
        db.execute(select(DraftSection).where(DraftSection.draft_id == draft.id)).scalars().all()
    )
    for old_sec in existing_sections:
        db.delete(old_sec)
    db.flush()

    now = datetime.now(timezone.utc)
    outline_items: list[dict[str, Any]] = []
    for idx, item in enumerate(extracted.sections, start=1):
        safe_sources = [sid for sid in item.mapped_source_ids if sid in valid_source_ids]
        sec = DraftSection(
            draft_id=draft.id,
            section_order=idx,
            heading=item.heading.strip()[:255],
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

    draft.outline_json = {"sections": outline_items}
    draft.status = "outline"
    draft.updated_at = now

    run = AgentRun(
        draft_id=draft.id,
        section_id=None,
        agent_role="writing",
        cycle_number=0,
        model_used=str(meta.get("model_used") or config.model_name),
        structured_output_json=draft.outline_json,
        prompt_tokens=int(meta.get("prompt_tokens", 0) or 0),
        completion_tokens=int(meta.get("completion_tokens", 0) or 0),
        estimated_cost_usd=float(meta.get("estimated_cost_usd", 0.0) or 0.0),
        created_at=now,
    )
    db.add(run)
    db.commit()
    db.refresh(draft)
    return draft


def build_performer_messages(
    db: Session,
    draft: WritingDraft,
    section: DraftSection,
    *,
    mode: str = "draft",
    selected_issues: list[EvaluatorIssue] | None = None,
    selected_suggestions: list[MaverickSuggestion] | None = None,
    user_guidance: str | None = None,
) -> list[dict[str, str]]:
    """Build context-rich Performer prompt with preceding summaries and mapped sources."""
    project = db.get(Project, draft.project_id)
    assert project is not None
    rules, _profile_name, sources, documents = _load_project_context(db, project)

    all_sections = list(
        db.execute(
            select(DraftSection)
            .where(DraftSection.draft_id == draft.id)
            .order_by(DraftSection.section_order.asc())
        )
        .scalars()
        .all()
    )

    outline_overview = "\n".join(
        f"{s.section_order}. {'  ' * max(0, s.level - 1)}{s.heading} (target: {s.target_words or 'N/A'} words)"
        for s in all_sections
    )

    preceding_summaries: list[str] = []
    for prev in all_sections:
        if prev.section_order < section.section_order and prev.content_markdown.strip():
            snippet = " ".join(prev.content_markdown.split())[:420]
            preceding_summaries.append(f"- {prev.heading}: {snippet}...")
    preceding_block = "\n".join(preceding_summaries) or "This is the first drafted section."

    mapped_ids = set(section.mapped_source_ids_json or [])
    mapped_sources = [s for s in sources if s.id in mapped_ids]
    other_sources = [s for s in sources if s.id not in mapped_ids]

    doc_context = "\n".join(
        f"- {d.original_filename}: {(d.extracted_text or '')[:1200]}"
        for d in documents[:3]
    ) or "None"

    mode_directive = WRITING_MODE_DIRECTIVES.get(
        draft.writing_mode, WRITING_MODE_DIRECTIVES["general_assignment"]
    )
    profile_directive = (
        f"Language: {project.language}. Citation style target: {draft.citation_style}. "
        + (f"Allowed languages: {rules.language_restrictions.allowed_languages}. " if rules else "")
        + (f"Notes: {rules.submission_notes}." if rules and rules.submission_notes else "")
    )

    citation_rule = (
        "When citing a source, you MUST use the exact token format [@source_id] or [@source_id, p. 12] "
        "using ONLY the UUID tokens listed under Verified Sources below. NEVER invent DOIs, authors, or [@id] tokens."
    )
    if draft.writing_mode == "creative_writing":
        citation_rule += " (Creative writing mode: citations are optional, only cite real tokens if referenced.)"

    system_prompt = (
        "You are the Performer academic writer for iLearner.\n"
        f"Mode directive: {mode_directive}\n"
        f"Profile constraints: {profile_directive}\n"
        f"{citation_rule}\n"
        "Write natural, authoritative prose without boilerplate openings like 'In today's rapidly evolving world'. "
        "Output ONLY the Markdown body content for this section (do not repeat the section heading unless subsections are needed)."
    )

    user_parts = [
        f"Draft Title: {draft.title}",
        f"Full Outline:\n{outline_overview}",
        f"Preceding Sections Context:\n{preceding_block}",
        f"Target Section #{section.section_order}: {section.heading}",
        f"Section Instructions: {section.instructions or 'Write a thorough, cohesive section.'}",
        f"Target Word Count: ~{section.target_words or 400} words",
        f"Primary Mapped Sources (prioritize citing these):\n{_format_sources_for_prompt(mapped_sources)}",
    ]
    if other_sources:
        user_parts.append(
            f"Additional Available Project Sources:\n{_format_sources_for_prompt(other_sources, compact=True)}"
        )
    user_parts.append(f"Project Document Context Snippets:\n{doc_context}")

    if mode == "revise":
        issues_text = "\n".join(
            f"- [{i.severity.upper()} | {i.category}] ({i.location}): {i.description} -> Fix: {i.suggested_action}"
            for i in (selected_issues or [])
        ) or "None specified."
        sugg_text = "\n".join(
            f"- [{s.angle_type}] {s.summary} (Rationale: {s.rationale})"
            for s in (selected_suggestions or [])
        ) or "None specified."
        user_parts.append(
            "REVISION TASK: Perform surgical revisions on the existing draft below to resolve ONLY the listed issues "
            "and integrate selected suggestions, while preserving valid paragraphs and verified [@source_id] citations.\n"
            f"Selected Evaluator Issues:\n{issues_text}\n"
            f"Selected Maverick Suggestions:\n{sugg_text}\n"
            f"User Guidance: {user_guidance or 'None'}\n\n"
            f"--- CURRENT DRAFT ---\n{section.content_markdown}"
        )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": "\n\n".join(user_parts)},
    ]


async def run_section_review(
    db: Session,
    draft: WritingDraft,
    section: DraftSection,
    *,
    cycle_number: int | None = None,
) -> SectionReviewResponse:
    """Execute Evaluator and Maverick concurrently and enforce programmatic citation integrity."""
    if not (section.content_markdown or "").strip():
        raise ValueError("Cannot review an empty section. Draft or write content first.")

    project = db.get(Project, draft.project_id)
    assert project is not None
    rules, _profile_name, sources, _docs = _load_project_context(db, project)
    valid_source_ids = {s.id for s in sources}
    active_cycle = section.current_cycle if cycle_number is None else cycle_number

    eval_config = resolve_model_for_role(db, "evaluation")
    mav_config = resolve_model_for_role(db, "creative")

    eval_system = (
        "You are an uncompromising academic Evaluator/Critic. Never rubber-stamp drafts.\n"
        "Inspect the section for: citation_integrity, unsupported_claim, tone, repetition, structure, rule_violation, clarity.\n"
        "Return strict JSON matching EvaluatorOutput: overall_assessment ('ready'|'minor_revisions'|'needs_revision'), "
        "revision_required (boolean), issues (list with id, category, severity, location, description, suggested_action)."
    )
    eval_user = (
        f"Writing Mode: {draft.writing_mode} | Target Words: {section.target_words or 'N/A'}\n"
        f"Section Heading: {section.heading}\n"
        f"Profile Rules: {json.dumps(rules.model_dump(mode='json'), ensure_ascii=False) if rules else 'None'}\n"
        f"Available Verified Sources:\n{_format_sources_for_prompt(sources, compact=True)}\n\n"
        f"--- SECTION CONTENT ---\n{section.content_markdown}"
    )

    mav_system = (
        "You are the Maverick analytical challenger. Identify non-obvious interpretations, counterarguments, "
        "methodological critiques, or research gaps.\n"
        "ANTI-FABRICATION RULE: Never invent facts, papers, or [@source_id] citations. If a suggestion needs new empirical evidence, "
        "set requires_source_verification=true.\n"
        'Return strict JSON matching MaverickOutput: {"suggestions": [{"id": "mav-1", "angle_type": "counterargument", "summary": "...", "rationale": "...", "requires_source_verification": false}]}.'
    )
    mav_user = (
        f"Draft Title: {draft.title} | Mode: {draft.writing_mode}\n"
        f"Section Heading: {section.heading}\n\n"
        f"--- SECTION CONTENT ---\n{section.content_markdown}"
    )

    eval_task = generate_structured(
        messages=[{"role": "system", "content": eval_system}, {"role": "user", "content": eval_user}],
        config=eval_config,
        schema_model=EvaluatorOutput,
    )
    mav_task = generate_structured(
        messages=[{"role": "system", "content": mav_system}, {"role": "user", "content": mav_user}],
        config=mav_config,
        schema_model=MaverickOutput,
    )

    eval_res, mav_res = await asyncio.gather(eval_task, mav_task, return_exceptions=True)

    if isinstance(eval_res, Exception):
        logger.warning("Evaluator returned malformed/failed output: %s", eval_res)
        eval_output = EvaluatorOutput(
            overall_assessment="minor_revisions",
            revision_required=True,
            issues=[
                EvaluatorIssue(
                    id="eval-fallback-1",
                    category="clarity",
                    severity="medium",
                    location="section",
                    description=f"Evaluator output recovery triggered ({type(eval_res).__name__}); manual review recommended.",
                    suggested_action="Review paragraph clarity and source grounding.",
                )
            ],
        )
        eval_meta: dict[str, Any] = {"model_used": eval_config.model_name}
    else:
        eval_output, eval_meta = eval_res

    if isinstance(mav_res, Exception):
        logger.warning("Maverick returned malformed/failed output: %s", mav_res)
        mav_output = MaverickOutput(suggestions=[])
        mav_meta: dict[str, Any] = {"model_used": mav_config.model_name}
    else:
        mav_output, mav_meta = mav_res

    # Programmatic citation integrity check overrides LLM approval if invalid tokens exist
    _cited_ids, violations = validate_section_citations(
        section.content_markdown,
        valid_source_ids,
        section_id=section.id,
        section_heading=section.heading,
    )
    for idx, viol in enumerate(violations, start=1):
        eval_output.issues.insert(
            0,
            EvaluatorIssue(
                id=f"cit-integrity-{idx}",
                category="citation_integrity",
                severity="high",
                location=str(viol["token"]),
                description=str(viol["reason"]),
                suggested_action="Replace with a valid [@source_id] from saved project sources or remove the unverified citation.",
            ),
        )
        eval_output.revision_required = True
        eval_output.overall_assessment = "needs_revision"

    now = datetime.now(timezone.utc)
    eval_run = AgentRun(
        draft_id=draft.id,
        section_id=section.id,
        agent_role="evaluation",
        cycle_number=active_cycle,
        model_used=str(eval_meta.get("model_used") or eval_config.model_name),
        structured_output_json=eval_output.model_dump(mode="json"),
        prompt_tokens=int(eval_meta.get("prompt_tokens", 0) or 0),
        completion_tokens=int(eval_meta.get("completion_tokens", 0) or 0),
        estimated_cost_usd=float(eval_meta.get("estimated_cost_usd", 0.0) or 0.0),
        created_at=now,
    )
    mav_run = AgentRun(
        draft_id=draft.id,
        section_id=section.id,
        agent_role="creative",
        cycle_number=active_cycle,
        model_used=str(mav_meta.get("model_used") or mav_config.model_name),
        structured_output_json=mav_output.model_dump(mode="json"),
        prompt_tokens=int(mav_meta.get("prompt_tokens", 0) or 0),
        completion_tokens=int(mav_meta.get("completion_tokens", 0) or 0),
        estimated_cost_usd=float(mav_meta.get("estimated_cost_usd", 0.0) or 0.0),
        created_at=now,
    )
    db.add(eval_run)
    db.add(mav_run)

    section.status = "needs_revision" if eval_output.revision_required else "approved"
    section.updated_at = now
    draft.status = "in_review"
    draft.updated_at = now
    db.commit()
    db.refresh(eval_run)
    db.refresh(mav_run)

    return SectionReviewResponse(
        section_id=section.id,
        cycle_number=active_cycle,
        evaluator=eval_output,
        maverick=mav_output,
        section_status=section.status,
        agent_runs=[
            AgentRunRead.model_validate(eval_run),
            AgentRunRead.model_validate(mav_run),
        ],
    )
