from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.models.document import ProjectDocument
from app.models.project import Project
from app.schemas.project import AcademicMode
from app.schemas.requirements import (
    ConfidenceEntry,
    ParsedRequirementsDraft,
    UniversityRules,
)
from app.services.ai_service import (
    generate_structured,
    map_litellm_error,
    resolve_model_for_role,
)
from app.utils.errors import AppError

MAX_GUIDELINE_CHARS = 50000

CONFIDENCE_KEYS = (
    "document_structure",
    "formatting.font_family",
    "formatting.font_size_pt",
    "formatting.line_spacing",
    "formatting.margins_mm",
    "formatting.alignment",
    "citation_style",
    "length_limits",
    "source_requirements.min_total_sources",
    "source_requirements.min_foreign_sources",
    "source_requirements.max_age_years",
    "language_restrictions",
    "domain_restrictions",
    "submission_notes",
)


class _LLMRequirementsExtraction(BaseModel):
    suggested_name: str = Field(default="University Coursework Standard")
    suggested_institution: str | None = None
    suggested_academic_mode: AcademicMode = "coursework"
    rules: UniversityRules = Field(default_factory=UniversityRules)
    confidence_map: dict[str, ConfidenceEntry] = Field(default_factory=dict)


def _normalize_confidence_map(
    raw_map: dict[str, ConfidenceEntry],
    rules: UniversityRules,
) -> dict[str, ConfidenceEntry]:
    normalized: dict[str, ConfidenceEntry] = {}
    for key in CONFIDENCE_KEYS:
        entry = raw_map.get(key)
        if entry is not None:
            normalized[key] = entry
        else:
            normalized[key] = ConfidenceEntry(
                status="uncertain",
                quote=None,
                note="Not clearly specified in the guideline text; please review.",
            )

    # Flag numeric limits/requirements that remained None as uncertain if not marked explicit
    if rules.length_limits.min_pages is None and rules.length_limits.max_pages is None:
        if normalized["length_limits"].status != "explicit":
            normalized["length_limits"].status = "uncertain"
    if rules.source_requirements.min_total_sources is None:
        if normalized["source_requirements.min_total_sources"].status != "explicit":
            normalized["source_requirements.min_total_sources"].status = "uncertain"

    if not rules.domain_restrictions.excluded_domains and normalized["domain_restrictions"].status == "explicit":
        normalized["domain_restrictions"].status = "uncertain"
        existing_note = (normalized["domain_restrictions"].note or "").strip()
        safeguard_note = "No excluded domains were extracted; please verify excluded domains manually."
        normalized["domain_restrictions"].note = (
            f"{existing_note} {safeguard_note}".strip() if existing_note else safeguard_note
        )

    margins = rules.formatting.margins_mm
    missing_margins = [
        side
        for side in ("top", "bottom", "left", "right")
        if getattr(margins, side) is None
    ]
    if missing_margins and normalized["formatting.margins_mm"].status == "explicit":
        existing_note = (normalized["formatting.margins_mm"].note or "").strip()
        margin_note = (
            f"Missing margin value(s): {', '.join(missing_margins)} — please confirm manually."
        )
        normalized["formatting.margins_mm"].note = (
            f"{existing_note} {margin_note}".strip() if existing_note else margin_note
        )

    for extra_key, extra_val in raw_map.items():
        if extra_key not in normalized:
            normalized[extra_key] = extra_val

    return normalized


def _prepare_guideline_text(
    text: str,
    max_chars: int = MAX_GUIDELINE_CHARS,
) -> tuple[str, bool, str | None]:
    """Keep full guideline text when within budget, or preserve head + tail with a clear warning."""
    if len(text) <= max_chars:
        return text, False, None

    head_chars = int(max_chars * 0.6)
    tail_chars = max_chars - head_chars
    omitted_chars = len(text) - max_chars
    marker = (
        f"\n\n[... {omitted_chars:,} middle characters omitted due to length limit ...]\n\n"
    )
    prepared = f"{text[:head_chars].rstrip()}{marker}{text[-tail_chars:].lstrip()}"
    warning = (
        f"Guideline document was {len(text):,} characters (limit {max_chars:,}). "
        f"Preserved the opening {head_chars:,} and closing {tail_chars:,} characters; "
        f"{omitted_chars:,} middle characters were omitted. Please review extracted rules carefully."
    )
    return prepared, True, warning


async def parse_guideline_document(
    db: Session,
    project: Project,
    document: ProjectDocument,
) -> ParsedRequirementsDraft:
    """Extract structured university rules and certainty tags from an uploaded guideline."""
    text = (document.extracted_text or "").strip()
    if not text:
        raise AppError(
            "Selected document has no extracted text to parse.",
            code="empty_document_text",
            status_code=400,
        )

    try:
        config = resolve_model_for_role(db, "research")
    except AppError:
        config = resolve_model_for_role(db, "general")

    clipped_text, was_truncated, truncation_warning = _prepare_guideline_text(text)
    system_prompt = (
        "You are an expert academic requirements analyst. Extract structured university formatting, "
        "structure, citation, source, language, and domain restrictions from the provided guideline text.\n"
        "Strict rules:\n"
        "1. Never fabricate requirements not supported by the text. Use null or empty list if unspecified.\n"
        "2. Populate confidence_map with keys: "
        + ", ".join(CONFIDENCE_KEYS)
        + ".\n"
        "3. Tag each field as:\n"
        "   - 'explicit': directly stated in the document (include a short verbatim 'quote').\n"
        "   - 'inferred': reasonably deduced from university/academic context (explain briefly in 'note').\n"
        "   - 'uncertain': missing or ambiguous; needs user confirmation.\n"
        "4. Normalize citation_style to one of: dstu-8302-2015, apa-7, mla, chicago, harvard, custom.\n"
        "5. Normalize language codes to ISO 639-1 (e.g. 'uk', 'en', 'ru').\n"
        "6. Return valid JSON matching the requested schema."
    )
    user_prompt = (
        f"Project title: {project.title}\n"
        f"Academic mode hint: {project.academic_mode}\n"
        f"Guideline filename: {document.original_filename}\n\n"
        f"--- GUIDELINE TEXT ---\n{clipped_text}"
    )

    try:
        extracted, meta = await generate_structured(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            config=config,
            schema_model=_LLMRequirementsExtraction,
        )
    except Exception as exc:
        error_code, message = map_litellm_error(exc)
        raise AppError(message, code=error_code, status_code=502) from exc

    normalized_confidence = _normalize_confidence_map(extracted.confidence_map, extracted.rules)
    return ParsedRequirementsDraft(
        suggested_name=extracted.suggested_name or f"{project.title} Requirements",
        suggested_institution=extracted.suggested_institution,
        suggested_academic_mode=extracted.suggested_academic_mode or project.academic_mode,  # type: ignore[arg-type]
        source_document_id=document.id,
        rules=extracted.rules,
        confidence_map=normalized_confidence,
        model_used=str(meta.get("model_used") or config.model_name),
        was_truncated=was_truncated,
        truncation_warning=truncation_warning,
    )
