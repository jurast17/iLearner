import json
import logging
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import ProjectDocument
from app.models.presentation import Presentation, PresentationSlide
from app.models.project import Project
from app.models.source import ProjectSource
from app.models.university_profile import UniversityProfile
from app.models.writing import DraftSection, WritingDraft
from app.schemas.presentation import (
    ContentDensity,
    GeneratePresentationFromPaperRequest,
    GeneratePresentationRequest,
    PresentationDetail,
    PresentationSlideRead,
    PresentationSummary,
    PresentationTheme,
    SlideContent,
    SlideCreateRequest,
    SlideLayoutType,
    SlideUpdateRequest,
)
from app.services.ai_service import ResolvedModelConfig, generate_structured, resolve_model_for_role
from app.services.citation_service import (
    CitationStyleKey,
    STYLE_LABELS,
    extract_cited_source_ids,
    format_project_bibliography,
    validate_section_citations,
)
from app.utils.errors import AppError

logger = logging.getLogger("ilearner.presentations")
LONG_DRAFT_CHAR_THRESHOLD = 35_000

PRESENTATION_THEMES: dict[PresentationTheme, dict[str, str]] = {
    "classic_navy": {
        "name": "Classic Academic Navy",
        "background": "#FFFFFF",
        "surface": "#F1F5F9",
        "primary": "#0F2A4A",
        "accent": "#2563EB",
        "text": "#0F172A",
        "muted": "#475569",
        "font_heading": "Calibri",
        "font_body": "Calibri",
    },
    "clean_slate": {
        "name": "Clean Minimalist Slate",
        "background": "#F8FAFC",
        "surface": "#FFFFFF",
        "primary": "#1E293B",
        "accent": "#0284C7",
        "text": "#0F172A",
        "muted": "#64748B",
        "font_heading": "Calibri",
        "font_body": "Calibri",
    },
    "warm_ivory": {
        "name": "Warm Ivory Serif",
        "background": "#FAF7F2",
        "surface": "#FFFFFF",
        "primary": "#442C1E",
        "accent": "#B45309",
        "text": "#292524",
        "muted": "#78716C",
        "font_heading": "Georgia",
        "font_body": "Calibri",
    },
    "modern_teal": {
        "name": "Modern Teal",
        "background": "#FFFFFF",
        "surface": "#F0FDFA",
        "primary": "#134E4A",
        "accent": "#0D9488",
        "text": "#0F172A",
        "muted": "#475569",
        "font_heading": "Calibri",
        "font_body": "Calibri",
    },
}


class _GeneratedSlideItem(BaseModel):
    layout_type: SlideLayoutType = "bullets"
    title: str
    content: SlideContent = Field(default_factory=SlideContent)
    speaker_notes: str = ""
    mapped_source_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _coerce_slide_item(cls, raw: Any) -> Any:
        if not isinstance(raw, dict):
            return raw
        data = dict(raw)
        valid_layouts = {
            "title",
            "agenda",
            "bullets",
            "two_column",
            "table",
            "chart",
            "key_takeaway",
            "references",
        }
        if data.get("layout_type") not in valid_layouts:
            data["layout_type"] = "bullets"
        if data.get("content") is None:
            data["content"] = {}
        if data.get("speaker_notes") is None:
            data["speaker_notes"] = ""
        if data.get("mapped_source_ids") is None:
            data["mapped_source_ids"] = []
        return data


class GeneratedPresentationPlan(BaseModel):
    title: str
    slides: list[_GeneratedSlideItem] = Field(default_factory=list)


# Backwards-compatibility alias for existing tests and callers
_PresentationDeckLLMOutput = GeneratedPresentationPlan


class _SectionCondensationOutput(BaseModel):
    key_points: list[str] = Field(default_factory=list)
    methods_or_findings: list[str] = Field(default_factory=list)
    numeric_data: list[str] = Field(default_factory=list)
    cited_source_ids: list[str] = Field(default_factory=list)


def validate_slide_deck(
    slides: list[_GeneratedSlideItem],
    *,
    valid_source_ids: set[str],
    content_density: ContentDensity,
    include_speaker_notes: bool,
) -> dict[int, list[str]]:
    """Run guardrail validation across every slide in a generated or edited deck."""
    results: dict[int, list[str]] = {}
    for idx, item in enumerate(slides):
        results[idx] = validate_single_slide(
            layout_type=item.layout_type,
            title=item.title.strip(),
            content=item.content,
            speaker_notes=item.speaker_notes,
            valid_source_ids=valid_source_ids,
            content_density=content_density,
            include_speaker_notes=include_speaker_notes,
        )
    return results


def validate_single_slide(
    *,
    layout_type: str,
    title: str,
    content: SlideContent,
    speaker_notes: str,
    valid_source_ids: set[str],
    content_density: ContentDensity,
    include_speaker_notes: bool,
) -> list[str]:
    """Audit slide pacing, structural completeness, and grounded citation tokens."""
    warnings: list[str] = []

    all_text_parts = [
        title,
        content.subtitle or "",
        *content.bullets,
        *content.left_column,
        *content.right_column,
        *content.table_headers,
        *(cell for row in content.table_rows for cell in row),
        content.takeaway_highlight or "",
    ]
    combined_text = " ".join(part for part in all_text_parts if part)
    word_count = len([w for w in combined_text.split() if w.strip()])

    if word_count > 70 and layout_type != "references":
        warnings.append(
            f"Slide contains {word_count} words (>70 word ceiling); trim text to prevent overcrowding."
        )

    bullet_count = len(content.bullets) + len(content.left_column) + len(content.right_column)
    density_cap = 4 if content_density == "concise" else 5
    if bullet_count > 6:
        warnings.append(
            f"Slide has {bullet_count} bullets (>6 hard limit); split into two slides for clarity."
        )
    elif bullet_count > density_cap:
        warnings.append(
            f"Slide has {bullet_count} bullets, exceeding the '{content_density}' target of {density_cap}."
        )

    if include_speaker_notes and not (speaker_notes or "").strip() and layout_type not in {"title", "references"}:
        warnings.append("Speaker notes are empty; add presenter talking points before defense.")

    if layout_type == "table" and (not content.table_headers or not content.table_rows):
        warnings.append("Table layout is missing headers or data rows.")

    if layout_type == "chart":
        if not content.chart_categories or not content.chart_series:
            warnings.append("Chart layout requires categories and at least one numeric series.")
        else:
            expected_len = len(content.chart_categories)
            if any(len(s.values) != expected_len for s in content.chart_series):
                warnings.append("Chart series value count does not match category labels count.")

    _cited, violations = validate_section_citations(combined_text, valid_source_ids)
    if violations:
        tokens = ", ".join(v.get("token") or "?" for v in violations)
        warnings.append(f"Unverified or malformed citation token(s): {tokens}")

    return warnings


def _build_project_source_context(
    db: Session,
    project: Project,
    draft_id: str | None,
) -> tuple[
    WritingDraft | None,
    list[DraftSection],
    list[ProjectSource],
    list[ProjectDocument],
    UniversityProfile | None,
]:
    draft: WritingDraft | None = None
    sections: list[DraftSection] = []
    if draft_id:
        draft = db.get(WritingDraft, draft_id)
        if draft is None or draft.project_id != project.id:
            raise AppError("Selected draft not found in this project.", code="draft_not_found", status_code=404)
        sections = list(
            db.execute(
                select(DraftSection)
                .where(DraftSection.draft_id == draft.id)
                .order_by(DraftSection.section_order.asc())
            )
            .scalars()
            .all()
        )

    sources = list(
        db.execute(select(ProjectSource).where(ProjectSource.project_id == project.id))
        .scalars()
        .all()
    )
    documents = list(
        db.execute(select(ProjectDocument).where(ProjectDocument.project_id == project.id))
        .scalars()
        .all()
    )
    profile = db.get(UniversityProfile, project.university_profile_id) if project.university_profile_id else None
    return draft, sections, sources, documents, profile


def _format_profile_summary(profile: UniversityProfile | None) -> str:
    if profile is None:
        return "University Profile: None"
    rules = profile.rules_json or {}
    citation_style = rules.get("citation_style", "dstu-8302-2015")
    formatting = rules.get("formatting") or {}
    return (
        f"University Profile: {profile.name} "
        f"(institution={profile.institution or 'N/A'}, mode={profile.academic_mode}, "
        f"citation_style={citation_style}, font={formatting.get('font_family') or 'N/A'})"
    )


def _resolve_bib_style(draft: WritingDraft | None, profile: UniversityProfile | None) -> CitationStyleKey:
    if draft and draft.citation_style in STYLE_LABELS:
        return draft.citation_style  # type: ignore[return-value]
    profile_style = (profile.rules_json or {}).get("citation_style") if profile else None
    if profile_style in STYLE_LABELS:
        return profile_style  # type: ignore[return-value]
    return "dstu-8302-2015"


async def _call_structured_with_repair(
    *,
    messages: list[dict[str, str]],
    config: ResolvedModelConfig,
    schema_model: type[Any],
) -> tuple[Any, dict[str, Any]]:
    """Invoke generate_structured and retry once with an explicit JSON repair prompt on parse error."""
    try:
        return await generate_structured(
            messages=messages,
            config=config,
            schema_model=schema_model,
        )
    except (ValueError, ValidationError, json.JSONDecodeError) as first_err:
        logger.warning("Structured presentation output failed validation (%s); running 1-shot JSON repair retry.", first_err)
        schema_json = json.dumps(schema_model.model_json_schema(), ensure_ascii=False)
        repair_messages = [
            *messages,
            {
                "role": "user",
                "content": (
                    f"Your previous response could not be parsed as valid JSON ({first_err}). "
                    "Return ONLY a single valid raw JSON object matching this exact schema with no markdown prose:\n"
                    f"{schema_json}"
                ),
            },
        ]
        return await generate_structured(
            messages=repair_messages,
            config=config,
            schema_model=schema_model,
        )


async def _condense_long_draft_sections(
    sections: list[DraftSection],
    config: ResolvedModelConfig,
) -> tuple[list[str], dict[str, Any]]:
    """Condense each non-empty section of a long paper so the final synthesis sees Introduction -> Conclusions."""
    condensed_blocks: list[str] = []
    prompt_tokens = 0
    completion_tokens = 0
    estimated_cost = 0.0
    model_used: str | None = None

    for sec in sections:
        body = (sec.content_markdown or "").strip()
        if not body:
            condensed_blocks.append(f"### Section {sec.section_order}: {sec.heading}\n(No body prose yet)")
            continue

        system_msg = (
            "You are condensing one academic chapter for downstream presentation synthesis.\n"
            "Extract key thesis/arguments, empirical methods or findings, exact numeric metrics present in the text (never invent numbers), "
            "and preserve exact [@source_id] citation IDs.\n"
            'Return strict JSON: {"key_points": ["..."], "methods_or_findings": ["..."], "numeric_data": ["..."], "cited_source_ids": ["uuid"]}.'
        )
        user_msg = (
            f"Section {sec.section_order}: {sec.heading}\n"
            f"Instructions: {sec.instructions or 'N/A'}\n\n"
            f"Full Section Text:\n{body[:16000]}"
        )
        summary, meta = await _call_structured_with_repair(
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            config=config,
            schema_model=_SectionCondensationOutput,
        )
        prompt_tokens += int(meta.get("prompt_tokens", 0) or 0)
        completion_tokens += int(meta.get("completion_tokens", 0) or 0)
        estimated_cost += float(meta.get("estimated_cost_usd", 0.0) or 0.0)
        model_used = meta.get("model_used") or model_used

        lines = [f"### Section {sec.section_order}: {sec.heading} (Condensed Digest)"]
        if summary.key_points:
            lines.append("Key Points: " + "; ".join(summary.key_points))
        if summary.methods_or_findings:
            lines.append("Methods & Findings: " + "; ".join(summary.methods_or_findings))
        if summary.numeric_data:
            lines.append("Observed Numeric Data: " + "; ".join(summary.numeric_data))
        if summary.cited_source_ids:
            lines.append("Cited Sources: " + ", ".join(f"[@{sid}]" for sid in summary.cited_source_ids))
        condensed_blocks.append("\n".join(lines))

    return condensed_blocks, {
        "model_used": model_used,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "estimated_cost_usd": estimated_cost,
    }


def _format_deck_context_prompt(
    project: Project,
    draft: WritingDraft | None,
    sections: list[DraftSection],
    sources: list[ProjectSource],
    documents: list[ProjectDocument],
    profile: UniversityProfile | None = None,
    condensed_blocks: list[str] | None = None,
) -> str:
    parts: list[str] = [
        f"Project Title: {project.title}",
        f"Project Description: {project.description or 'N/A'}",
        _format_profile_summary(profile),
    ]
    valid_source_ids = {s.id for s in sources}
    cited_in_draft: set[str] = set()
    if draft:
        parts.append(f"Source Draft Title: {draft.title} (mode={draft.writing_mode}, style={draft.citation_style})")
        cited_in_draft = set(
            extract_cited_source_ids([(sec.content_markdown or "") for sec in sections], valid_source_ids)
        )
        if condensed_blocks is not None:
            parts.extend(condensed_blocks)
        else:
            for sec in sections:
                body = (sec.content_markdown or "").strip()
                snippet = body if body else "(Section outline only, no body prose yet)"
                parts.append(
                    f"### Section {sec.section_order}: {sec.heading}\n"
                    f"Instructions: {sec.instructions or ''}\n{snippet}"
                )
    else:
        for doc in documents[:4]:
            parts.append(f"### Document: {doc.original_filename}\n{(doc.extracted_text or '')[:2200]}")

    source_lines = []
    for src in sources:
        author = src.authors_json[0].get("family", "") if src.authors_json else ""
        cited_marker = " [CITED IN PAPER]" if src.id in cited_in_draft else ""
        source_lines.append(f"- [@{src.id}] {author} ({src.publication_year or 'n.d.'}) — {src.title}{cited_marker}")
    parts.append("Verified Project Sources:\n" + ("\n".join(source_lines) or "None"))
    return "\n\n".join(parts)


async def generate_presentation(
    db: Session,
    project: Project,
    payload: GeneratePresentationRequest,
    *,
    require_non_empty_draft: bool = False,
) -> tuple[Presentation, dict[str, Any]]:
    """Plan and generate a structured, non-overcrowded academic slide deck."""
    draft, sections, sources, documents, profile = _build_project_source_context(db, project, payload.draft_id)
    if require_non_empty_draft:
        if draft is None:
            raise AppError("Selected draft not found in this project.", code="draft_not_found", status_code=404)
        total_chars = sum(len((s.content_markdown or "").strip()) for s in sections)
        if total_chars == 0:
            raise AppError(
                "Selected draft has no written content yet. Draft at least one section in Writing Studio before generating a presentation.",
                code="empty_draft",
                status_code=400,
            )

    valid_source_ids = {s.id for s in sources}
    source_by_id = {s.id: s for s in sources}
    deck_lang = payload.language or ("en" if project.language == "en" else "uk")
    config = resolve_model_for_role(db, "writing")

    total_draft_chars = sum(len((s.content_markdown or "").strip()) for s in sections) if draft else 0
    was_condensed = False
    condensed_blocks: list[str] | None = None
    prompt_tokens = 0
    completion_tokens = 0
    estimated_cost_usd = 0.0

    if draft and total_draft_chars > LONG_DRAFT_CHAR_THRESHOLD:
        condensed_blocks, condense_meta = await _condense_long_draft_sections(sections, config)
        was_condensed = True
        prompt_tokens += int(condense_meta.get("prompt_tokens", 0) or 0)
        completion_tokens += int(condense_meta.get("completion_tokens", 0) or 0)
        estimated_cost_usd += float(condense_meta.get("estimated_cost_usd", 0.0) or 0.0)

    density_rule = (
        "CONCISE MODE: Max 4 bullets per slide, max 12 words per bullet."
        if payload.content_density == "concise"
        else "BALANCED MODE: Max 5 bullets per slide, max 16 words per bullet."
    )
    defense_note = (
        "Follow Ukrainian academic defense progression (курсова/дипломна): "
        "1) Title Slide -> 2) Relevance, Object, Subject & Aim -> 3) Research Methods -> "
        "4) Key Theoretical Core -> 5+) Practical / Empirical Results -> "
        "Conclusions -> References -> Thank You / Q&A."
        if payload.presentation_type == "coursework_defense"
        else f"Follow clear logical progression suited for '{payload.presentation_type}'."
    )
    chart_rule = (
        "Use 'chart' or 'table' layout ONLY if concrete numeric data or structured comparisons genuinely exist in the paper. NEVER invent statistics or fake numbers."
        if payload.include_tables_and_charts
        else "Do not use 'table' or 'chart' layouts; prefer 'bullets', 'two_column', or 'key_takeaway'."
    )
    citation_rule = (
        "When referencing literature on a slide, cite ONLY verified [@source_id] tokens from Verified Project Sources as separate tokens (e.g. [@uuid]) and list those exact IDs in mapped_source_ids."
        if payload.include_citations
        else "Omit in-text [@source_id] tags from slide bullets (keep a clean final references slide if sources exist)."
    )

    system_prompt = (
        "You are an expert academic presentation architect.\n"
        f"Target Language: {'Ukrainian (українська мова)' if deck_lang == 'uk' else 'English'}.\n"
        f"Target Slide Count: {payload.target_slide_count} slides.\n"
        "SYNTHESIS RULE: Real synthesis, NOT copy-paste! Extract core thesis, aims, methods, key arguments, practical results, and conclusions into punchy slide bullets, while placing rich spoken explanation (2-4 concise spoken sentences) in speaker_notes.\n"
        f"{defense_note}\n"
        f"{density_rule}\n"
        f"{chart_rule}\n"
        f"{citation_rule}\n"
        "ZERO FABRICATION: Only include mapped_source_ids that verbatim exist in Verified Project Sources.\n"
        "Allowed layout_type values: 'title', 'agenda', 'bullets', 'two_column', 'table', 'chart', 'key_takeaway', 'references'.\n"
        'Return strict JSON: {"title": "...", "slides": [{"layout_type": "title", "title": "...", '
        '"content": {"subtitle": "...", "bullets": [], "left_column": [], "right_column": [], "table_headers": [], "table_rows": [], '
        '"chart_type": null, "chart_categories": [], "chart_series": [], "takeaway_highlight": null, "references": []}, '
        '"speaker_notes": "...", "mapped_source_ids": ["uuid"]}]}.'
    )
    user_prompt = _format_deck_context_prompt(
        project,
        draft,
        sections,
        sources,
        documents,
        profile=profile,
        condensed_blocks=condensed_blocks,
    )
    if payload.custom_instructions and payload.custom_instructions.strip():
        user_prompt = f"User Focus Instructions: {payload.custom_instructions.strip()}\n\n{user_prompt}"
    if payload.title:
        user_prompt = f"Requested Presentation Title: {payload.title}\n\n{user_prompt}"

    generated, meta = await _call_structured_with_repair(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        config=config,
        schema_model=GeneratedPresentationPlan,
    )
    prompt_tokens += int(meta.get("prompt_tokens", 0) or 0)
    completion_tokens += int(meta.get("completion_tokens", 0) or 0)
    estimated_cost_usd = round(estimated_cost_usd + float(meta.get("estimated_cost_usd", 0.0) or 0.0), 8)

    # Filter hallucinated mapped_source_ids & collect all valid sources actually used across slides
    flagged_source_ids: list[str] = []
    seen_flagged: set[str] = set()
    used_source_ids: list[str] = []
    seen_used: set[str] = set()
    sanitized_slides: list[_GeneratedSlideItem] = []
    slide_flagged_map: dict[int, list[str]] = {}

    for idx, item in enumerate(generated.slides):
        valid_mapped: list[str] = []
        invalid_mapped: list[str] = []
        for sid in item.mapped_source_ids:
            if sid in valid_source_ids:
                if sid not in valid_mapped:
                    valid_mapped.append(sid)
            else:
                invalid_mapped.append(sid)
                if sid not in seen_flagged:
                    seen_flagged.add(sid)
                    flagged_source_ids.append(sid)
        if invalid_mapped:
            slide_flagged_map[idx] = invalid_mapped

        slide_texts = [
            item.title,
            item.content.subtitle or "",
            *item.content.bullets,
            *item.content.left_column,
            *item.content.right_column,
            *(cell for row in item.content.table_rows for cell in row),
            item.content.takeaway_highlight or "",
            item.speaker_notes,
        ]
        inline_cited = extract_cited_source_ids(slide_texts, valid_source_ids)
        for sid in [*valid_mapped, *inline_cited]:
            if sid not in seen_used:
                seen_used.add(sid)
                used_source_ids.append(sid)

        sanitized_slides.append(
            _GeneratedSlideItem(
                layout_type=item.layout_type,
                title=item.title,
                content=item.content,
                speaker_notes=item.speaker_notes.strip() if payload.include_speaker_notes else "",
                mapped_source_ids=valid_mapped,
            )
        )

    # Auto-populate existing references slide or append one if sources were used across slides
    if used_source_ids:
        used_sources = [source_by_id[sid] for sid in used_source_ids if sid in source_by_id]
        bib = format_project_bibliography(used_sources, style=_resolve_bib_style(draft, profile))
        formatted_lines = [entry.bibliography for entry in bib.entries]
        existing_ref_slide = next((sl for sl in sanitized_slides if sl.layout_type == "references"), None)
        if existing_ref_slide is not None:
            if not existing_ref_slide.content.references:
                existing_ref_slide.content.references = formatted_lines
            if not existing_ref_slide.mapped_source_ids:
                existing_ref_slide.mapped_source_ids = list(used_source_ids)
        elif payload.include_citations and formatted_lines:
            ref_title = "Список використаних джерел" if deck_lang == "uk" else "References"
            sanitized_slides.append(
                _GeneratedSlideItem(
                    layout_type="references",
                    title=ref_title,
                    content=SlideContent(references=formatted_lines),
                    speaker_notes="",
                    mapped_source_ids=list(used_source_ids),
                )
            )

    deck_warnings = validate_slide_deck(
        sanitized_slides,
        valid_source_ids=valid_source_ids,
        content_density=payload.content_density,
        include_speaker_notes=payload.include_speaker_notes,
    )

    now = datetime.now(timezone.utc)
    pres = Presentation(
        project_id=project.id,
        draft_id=draft.id if draft else None,
        title=(payload.title or generated.title or f"{project.title} Presentation")[:255],
        presentation_type=payload.presentation_type,
        language=deck_lang,
        theme=payload.theme,
        content_density=payload.content_density,
        target_slide_count=payload.target_slide_count,
        include_speaker_notes=payload.include_speaker_notes,
        include_citations=payload.include_citations,
        status="draft",
        created_at=now,
        updated_at=now,
    )
    db.add(pres)
    db.flush()

    for idx, item in enumerate(sanitized_slides, start=1):
        warnings = list(deck_warnings.get(idx - 1, []))
        invalid_ids = slide_flagged_map.get(idx - 1, [])
        if invalid_ids:
            warnings.append(
                f"Removed unverified mapped source ID(s): {', '.join(invalid_ids)}"
            )
        slide = PresentationSlide(
            presentation_id=pres.id,
            slide_order=idx,
            layout_type=item.layout_type,
            title=item.title.strip()[:255] or f"Slide {idx}",
            content_json=item.content.model_dump(mode="json"),
            speaker_notes=item.speaker_notes,
            mapped_source_ids_json=item.mapped_source_ids,
            warnings_json=warnings,
            updated_at=now,
        )
        db.add(slide)

    project.updated_at = now
    db.commit()
    db.refresh(pres)
    telemetry: dict[str, Any] = {
        "model_used": meta.get("model_used") or config.model_name,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "estimated_cost_usd": estimated_cost_usd,
        "was_condensed": was_condensed,
        "flagged_source_ids": flagged_source_ids,
    }
    return pres, telemetry


async def generate_presentation_from_paper(
    db: Session,
    project: Project,
    payload: GeneratePresentationFromPaperRequest,
) -> tuple[Presentation, dict[str, Any]]:
    """Synthesize a presentation specifically from an existing non-empty in-app writing draft."""
    return await generate_presentation(db, project, payload, require_non_empty_draft=True)


async def regenerate_single_slide(
    db: Session,
    pres: Presentation,
    slide: PresentationSlide,
    instruction: str,
) -> PresentationSlide:
    """Regenerate a single slide via the writing agent while preserving surrounding slides."""
    project = db.get(Project, pres.project_id)
    assert project is not None
    sources = list(
        db.execute(select(ProjectSource).where(ProjectSource.project_id == project.id))
        .scalars()
        .all()
    )
    valid_source_ids = {s.id for s in sources}
    config = resolve_model_for_role(db, "writing")

    system_prompt = (
        "You are regenerating ONE slide inside an academic presentation.\n"
        f"Presentation Title: {pres.title} | Language: {pres.language} | Density: {pres.content_density}.\n"
        "Apply the user's instruction accurately while keeping slide text concise and scannable.\n"
        "Never invent numbers or fake [@source_id] tokens.\n"
        'Return strict JSON: {"layout_type": "bullets", "title": "...", '
        '"content": {"subtitle": null, "bullets": ["..."], "left_column": [], "right_column": [], "table_headers": [], "table_rows": [], '
        '"chart_type": null, "chart_categories": [], "chart_series": [], "takeaway_highlight": null, "references": []}, '
        '"speaker_notes": "...", "mapped_source_ids": ["uuid"]}.'
    )
    user_prompt = (
        f"Current Slide (#{slide.slide_order}, layout={slide.layout_type}):\n"
        f"Title: {slide.title}\n"
        f"Content JSON: {json.dumps(slide.content_json, ensure_ascii=False)}\n"
        f"Speaker Notes: {slide.speaker_notes}\n\n"
        f"Available Verified Source IDs: {', '.join(s.id for s in sources) or 'None'}\n\n"
        f"User Revision Instruction: {instruction}"
    )

    updated_item, _meta = await generate_structured(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        config=config,
        schema_model=_GeneratedSlideItem,
    )

    safe_sources = [sid for sid in updated_item.mapped_source_ids if sid in valid_source_ids]
    notes = updated_item.speaker_notes.strip() if pres.include_speaker_notes else ""
    warnings = validate_single_slide(
        layout_type=updated_item.layout_type,
        title=updated_item.title.strip(),
        content=updated_item.content,
        speaker_notes=notes,
        valid_source_ids=valid_source_ids,
        content_density=pres.content_density,  # type: ignore[arg-type]
        include_speaker_notes=pres.include_speaker_notes,
    )

    now = datetime.now(timezone.utc)
    slide.layout_type = updated_item.layout_type
    slide.title = updated_item.title.strip()[:255] or slide.title
    slide.content_json = updated_item.content.model_dump(mode="json")
    slide.speaker_notes = notes
    slide.mapped_source_ids_json = safe_sources
    slide.warnings_json = warnings
    slide.updated_at = now
    pres.updated_at = now
    db.commit()
    db.refresh(slide)
    return slide


def create_manual_slide(
    db: Session,
    pres: Presentation,
    payload: SlideCreateRequest,
) -> PresentationSlide:
    """Append a manually created slide and run guardrail validation."""
    sources = list(
        db.execute(select(ProjectSource.id).where(ProjectSource.project_id == pres.project_id))
        .scalars()
        .all()
    )
    valid_source_ids = set(sources)
    existing_count = len(
        db.execute(select(PresentationSlide.id).where(PresentationSlide.presentation_id == pres.id))
        .scalars()
        .all()
    )

    safe_sources = [sid for sid in payload.mapped_source_ids if sid in valid_source_ids]
    warnings = validate_single_slide(
        layout_type=payload.layout_type,
        title=payload.title.strip(),
        content=payload.content,
        speaker_notes=payload.speaker_notes,
        valid_source_ids=valid_source_ids,
        content_density=pres.content_density,  # type: ignore[arg-type]
        include_speaker_notes=pres.include_speaker_notes,
    )
    now = datetime.now(timezone.utc)
    slide = PresentationSlide(
        presentation_id=pres.id,
        slide_order=existing_count + 1,
        layout_type=payload.layout_type,
        title=payload.title.strip(),
        content_json=payload.content.model_dump(mode="json"),
        speaker_notes=payload.speaker_notes,
        mapped_source_ids_json=safe_sources,
        warnings_json=warnings,
        updated_at=now,
    )
    pres.updated_at = now
    db.add(slide)
    db.commit()
    db.refresh(slide)
    return slide


def update_slide_record(
    db: Session,
    pres: Presentation,
    slide: PresentationSlide,
    payload: SlideUpdateRequest,
) -> PresentationSlide:
    """Update a slide's layout, title, content, or speaker notes and re-validate."""
    sources = list(
        db.execute(select(ProjectSource.id).where(ProjectSource.project_id == pres.project_id))
        .scalars()
        .all()
    )
    valid_source_ids = set(sources)

    if payload.title is not None:
        slide.title = payload.title.strip()
    if payload.layout_type is not None:
        slide.layout_type = payload.layout_type
    if payload.content is not None:
        slide.content_json = payload.content.model_dump(mode="json")
    if payload.speaker_notes is not None:
        slide.speaker_notes = payload.speaker_notes
    if payload.mapped_source_ids is not None:
        slide.mapped_source_ids_json = [sid for sid in payload.mapped_source_ids if sid in valid_source_ids]

    content_obj = SlideContent.model_validate(slide.content_json or {})
    slide.warnings_json = validate_single_slide(
        layout_type=slide.layout_type,
        title=slide.title,
        content=content_obj,
        speaker_notes=slide.speaker_notes,
        valid_source_ids=valid_source_ids,
        content_density=pres.content_density,  # type: ignore[arg-type]
        include_speaker_notes=pres.include_speaker_notes,
    )
    now = datetime.now(timezone.utc)
    slide.updated_at = now
    pres.updated_at = now
    db.commit()
    db.refresh(slide)
    return slide


def to_slide_read(slide: PresentationSlide) -> PresentationSlideRead:
    return PresentationSlideRead(
        id=slide.id,
        presentation_id=slide.presentation_id,
        slide_order=slide.slide_order,
        layout_type=slide.layout_type,  # type: ignore[arg-type]
        title=slide.title,
        content=SlideContent.model_validate(slide.content_json or {}),
        speaker_notes=slide.speaker_notes,
        mapped_source_ids=list(slide.mapped_source_ids_json or []),
        warnings=list(slide.warnings_json or []),
        updated_at=slide.updated_at,
    )


def to_presentation_summary(db: Session, pres: Presentation) -> PresentationSummary:
    slides = list(
        db.execute(
            select(PresentationSlide.id).where(PresentationSlide.presentation_id == pres.id)
        )
        .scalars()
        .all()
    )
    return PresentationSummary(
        id=pres.id,
        project_id=pres.project_id,
        draft_id=pres.draft_id,
        title=pres.title,
        presentation_type=pres.presentation_type,  # type: ignore[arg-type]
        language=pres.language,
        theme=pres.theme,  # type: ignore[arg-type]
        content_density=pres.content_density,  # type: ignore[arg-type]
        target_slide_count=pres.target_slide_count,
        include_speaker_notes=pres.include_speaker_notes,
        include_citations=pres.include_citations,
        status=pres.status,
        slide_count=len(slides),
        created_at=pres.created_at,
        updated_at=pres.updated_at,
    )


def to_presentation_detail(
    db: Session,
    pres: Presentation,
    model_used: str | None = None,
    telemetry: dict[str, Any] | None = None,
) -> PresentationDetail:
    slides = list(
        db.execute(
            select(PresentationSlide)
            .where(PresentationSlide.presentation_id == pres.id)
            .order_by(PresentationSlide.slide_order.asc())
        )
        .scalars()
        .all()
    )
    summary = to_presentation_summary(db, pres)
    t = telemetry or {}
    return PresentationDetail(
        **summary.model_dump(),
        slides=[to_slide_read(s) for s in slides],
        model_used=t.get("model_used") if telemetry is not None else model_used,
        prompt_tokens=int(t.get("prompt_tokens", 0) or 0),
        completion_tokens=int(t.get("completion_tokens", 0) or 0),
        estimated_cost_usd=float(t.get("estimated_cost_usd", 0.0) or 0.0),
        was_condensed=bool(t.get("was_condensed", False)),
        flagged_source_ids=list(t.get("flagged_source_ids") or []),
    )
