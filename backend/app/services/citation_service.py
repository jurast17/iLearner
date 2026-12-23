import re
import sys
from pathlib import Path
from typing import Any, Literal

from citeproc import (
    Citation,
    CitationItem,
    CitationStylesBibliography,
    CitationStylesStyle,
    formatter,
)
from citeproc.source.json import CiteProcJSON

from app.models.source import ProjectSource
from app.schemas.research import FormattedBibliographyResponse, FormattedCitationItem

CitationStyleKey = Literal["dstu-8302-2015", "apa-7", "mla", "chicago", "harvard"]

RAW_CITATION_BLOCK_RE = re.compile(r"\[@[^\]]*\]")
CITATION_TOKEN_RE = re.compile(
    r"^\[@([A-Za-z0-9\-_]+)(?:,\s*(?:pp?\.|с\.)\s*([^\]]+?))?\]$"
)

def _resolve_csl_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundled = Path(sys._MEIPASS) / "app" / "csl_styles"  # type: ignore[attr-defined]
        if bundled.exists():
            return bundled
    return Path(__file__).resolve().parent.parent / "csl_styles"


CSL_DIR = _resolve_csl_dir()

STYLE_LABELS: dict[CitationStyleKey, str] = {
    "dstu-8302-2015": "DSTU 8302:2015 (ДСТУ 8302:2015)",
    "apa-7": "APA 7th Edition",
    "mla": "MLA 9th Edition",
    "chicago": "Chicago (Author-Date)",
    "harvard": "Harvard",
}

_CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")


def _is_cyrillic_text(text: str | None) -> bool:
    return bool(text and _CYRILLIC_RE.search(text))


def _source_sort_key(source: ProjectSource) -> tuple[int, str, int]:
    """Sort Cyrillic sources before Latin sources, then alphabetically by lead author/title."""
    authors = source.authors_json or []
    lead = ""
    if authors:
        first = authors[0]
        lead = str(first.get("family") or first.get("literal") or "").strip()
    if not lead:
        lead = source.title.strip()

    is_cyrillic = _is_cyrillic_text(lead) or (
        (source.language or "").lower() in ("uk", "ru", "bg", "sr", "be") and _is_cyrillic_text(source.title)
    )
    script_rank = 0 if is_cyrillic else 1
    return (script_rank, lead.lower(), source.publication_year or 9999)


def _to_csl_item(source: ProjectSource) -> dict[str, Any]:
    base = dict(source.csl_json or {})
    base["id"] = source.id
    if not base.get("title"):
        base["title"] = source.title
    if not base.get("type"):
        base["type"] = "article-journal" if source.source_type == "journal-article" else source.source_type
    if not base.get("author") and source.authors_json:
        base["author"] = [
            {"literal": a["literal"]}
            if a.get("literal")
            else {k: v for k, v in {"family": a.get("family", ""), "given": a.get("given", "")}.items() if v}
            for a in source.authors_json
        ]
    if not base.get("issued") and source.publication_year is not None:
        base["issued"] = {"date-parts": [[source.publication_year]]}
    if not base.get("container-title") and source.venue:
        base["container-title"] = source.venue
    if not base.get("DOI") and source.doi:
        base["DOI"] = source.doi
    if not base.get("URL") and source.url:
        base["URL"] = source.url
    if not base.get("language") and source.language:
        base["language"] = source.language
    return base


def _format_initials(given: str) -> str:
    parts = [p.strip() for p in given.replace("-", " ").split() if p.strip()]
    return " ".join(f"{p[0]}." for p in parts)


def _format_author_dstu_prefix(author: dict[str, Any]) -> str:
    if author.get("literal"):
        return str(author["literal"]).strip()
    family = str(author.get("family") or "").strip()
    given = str(author.get("given") or "").strip()
    initials = _format_initials(given)
    return f"{family} {initials}".strip() if initials else family


def _format_author_dstu_slash(author: dict[str, Any]) -> str:
    if author.get("literal"):
        return str(author["literal"]).strip()
    family = str(author.get("family") or "").strip()
    given = str(author.get("given") or "").strip()
    initials = _format_initials(given)
    return f"{initials} {family}".strip() if initials else family


def _format_dstu_8302_2015(sources: list[ProjectSource]) -> FormattedBibliographyResponse:
    """Format bibliography per DSTU 8302:2015 with Cyrillic-first sorting & bilingual rules."""
    sorted_sources = sorted(sources, key=_source_sort_key)
    entries: list[FormattedCitationItem] = []

    for idx, src in enumerate(sorted_sources, start=1):
        csl = _to_csl_item(src)
        authors: list[dict[str, Any]] = list(csl.get("author") or [])
        title = str(csl.get("title") or src.title).strip().rstrip(".")
        venue = str(csl.get("container-title") or src.venue or "").strip().rstrip(".")
        year = src.publication_year
        volume = str(csl.get("volume") or "").strip()
        issue = str(csl.get("issue") or "").strip()
        page = str(csl.get("page") or "").strip()
        doi = str(csl.get("DOI") or src.doi or "").strip()
        url = str(csl.get("URL") or src.url or "").strip()

        is_uk_or_cyrillic = _is_cyrillic_text(title) or (src.language or "").lower() == "uk"
        et_al = "та ін." if is_uk_or_cyrillic else "et al."
        vol_label = "Т." if is_uk_or_cyrillic else "Vol."
        no_label = "№" if is_uk_or_cyrillic else "No."
        page_label = "С." if is_uk_or_cyrillic else "P."

        if 1 <= len(authors) <= 3:
            author_prefix = ", ".join(_format_author_dstu_prefix(a) for a in authors).rstrip(".")
            head = f"{author_prefix}. {title}."
        elif len(authors) >= 4:
            slash_first = _format_author_dstu_slash(authors[0])
            head = f"{title} / {slash_first} {et_al.rstrip('.')}."
        else:
            head = f"{title}."

        segments: list[str] = [head]
        if venue:
            segments.append(f"{venue}.")
        if year is not None:
            segments.append(f"{year}.")
        if volume:
            segments.append(f"{vol_label} {volume}.")
        if issue:
            segments.append(f"{no_label} {issue}.")
        if page:
            segments.append(f"{page_label} {page}.")
        if doi:
            segments.append(f"DOI: {doi}.")
        elif url:
            segments.append(f"URL: {url}.")

        formatted_line = f"{idx}. " + " ".join(segments)
        entries.append(
            FormattedCitationItem(
                source_id=src.id,
                title=src.title,
                in_text=f"[{idx}]",
                bibliography=formatted_line,
            )
        )

    return FormattedBibliographyResponse(
        style="dstu-8302-2015",
        style_label=STYLE_LABELS["dstu-8302-2015"],
        bibliography_text="\n".join(item.bibliography for item in entries),
        entries=entries,
    )


def _format_with_citeproc(
    sources: list[ProjectSource],
    style_key: CitationStyleKey,
) -> FormattedBibliographyResponse:
    csl_path = CSL_DIR / f"{style_key}.csl"
    style = CitationStylesStyle(str(csl_path), validate=False)
    items = [_to_csl_item(src) for src in sources]
    bib = CitationStylesBibliography(style, CiteProcJSON(items), formatter.plain)

    citations_by_id: dict[str, Citation] = {}
    for src in sources:
        citation = Citation([CitationItem(src.id)])
        bib.register(citation)
        citations_by_id[src.id] = citation

    raw_entries = [str(entry).strip() for entry in bib.bibliography()]
    # Map rendered bibliography lines back to ordered source IDs from bib.keys
    ordered_keys = list(getattr(bib, "keys", [s.id for s in sources]))
    source_by_id = {s.id: s for s in sources}

    entries: list[FormattedCitationItem] = []
    for pos, item_id in enumerate(ordered_keys):
        src = source_by_id.get(item_id)
        if src is None:
            continue
        bib_line = raw_entries[pos] if pos < len(raw_entries) else src.title
        try:
            in_text = str(bib.cite(citations_by_id[item_id], lambda _err: None)).strip()
        except Exception:
            in_text = f"({src.publication_year or 'n.d.'})"
        entries.append(
            FormattedCitationItem(
                source_id=src.id,
                title=src.title,
                in_text=in_text,
                bibliography=bib_line,
            )
        )

    return FormattedBibliographyResponse(
        style=style_key,
        style_label=STYLE_LABELS[style_key],
        bibliography_text="\n".join(item.bibliography for item in entries),
        entries=entries,
    )


def format_project_bibliography(
    sources: list[ProjectSource],
    style: CitationStyleKey = "dstu-8302-2015",
) -> FormattedBibliographyResponse:
    """Format saved project sources dynamically in the requested CSL style without mutating DB records."""
    if not sources:
        return FormattedBibliographyResponse(
            style=style,
            style_label=STYLE_LABELS[style],
            bibliography_text="",
            entries=[],
        )
    if style == "dstu-8302-2015":
        return _format_dstu_8302_2015(sources)
    return _format_with_citeproc(sources, style)


def validate_section_citations(
    text: str,
    valid_source_ids: set[str],
    *,
    section_id: str | None = None,
    section_heading: str | None = None,
) -> tuple[list[str], list[dict[str, str | None]]]:
    """Scan markdown for [@source_id] tokens and flag unmapped or malformed citations."""
    cited_ids: list[str] = []
    seen_cited: set[str] = set()
    violations: list[dict[str, str | None]] = []

    for match in RAW_CITATION_BLOCK_RE.finditer(text or ""):
        raw_token = match.group(0)
        parsed = CITATION_TOKEN_RE.match(raw_token.strip())
        if not parsed:
            violations.append(
                {
                    "token": raw_token,
                    "source_id": None,
                    "section_id": section_id,
                    "section_heading": section_heading,
                    "reason": "Malformed citation token syntax; expected [@source_id] or [@source_id, p. X].",
                }
            )
            continue

        source_id = parsed.group(1)
        if source_id not in valid_source_ids:
            violations.append(
                {
                    "token": raw_token,
                    "source_id": source_id,
                    "section_id": section_id,
                    "section_heading": section_heading,
                    "reason": f"Citation references unknown or unverified source ID '{source_id}'.",
                }
            )
            continue

        if source_id not in seen_cited:
            cited_ids.append(source_id)
            seen_cited.add(source_id)

    return cited_ids, violations


def extract_cited_source_ids(texts: list[str], valid_source_ids: set[str]) -> list[str]:
    """Collect ordered unique valid cited source IDs across multiple markdown sections."""
    ordered: list[str] = []
    seen: set[str] = set()
    for text in texts:
        cited, _violations = validate_section_citations(text, valid_source_ids)
        for sid in cited:
            if sid not in seen:
                ordered.append(sid)
                seen.add(sid)
    return ordered


def _insert_page_locator(in_text: str, page_locator: str | None, is_cyrillic: bool, style: CitationStyleKey) -> str:
    if not page_locator:
        return in_text
    cleaned_page = page_locator.strip()
    if style == "dstu-8302-2015":
        page_label = "с." if is_cyrillic else "p."
        if in_text.endswith("]"):
            return f"{in_text[:-1]}, {page_label} {cleaned_page}]"
        return f"{in_text}, {page_label} {cleaned_page}"
    if in_text.endswith(")"):
        return f"{in_text[:-1]}, p. {cleaned_page})"
    return f"{in_text}, p. {cleaned_page}"


def resolve_citations_in_markdown(
    markdown_texts: list[str],
    sources: list[ProjectSource],
    *,
    style: CitationStyleKey = "dstu-8302-2015",
    include_all_sources: bool = False,
) -> tuple[list[str], FormattedBibliographyResponse]:
    """Replace [@source_id] tokens across sections and build matching bibliography."""
    source_by_id = {s.id: s for s in sources}
    valid_ids = set(source_by_id.keys())
    cited_ids = extract_cited_source_ids(markdown_texts, valid_ids)

    if include_all_sources:
        bib_sources = list(sources)
    else:
        bib_sources = [source_by_id[sid] for sid in cited_ids if sid in source_by_id]

    bibliography = format_project_bibliography(bib_sources, style=style)
    in_text_by_id = {entry.source_id: entry.in_text for entry in bibliography.entries}

    def _replace_match(match: re.Match[str]) -> str:
        raw_token = match.group(0)
        parsed = CITATION_TOKEN_RE.match(raw_token.strip())
        if not parsed:
            return raw_token
        sid = parsed.group(1)
        locator = parsed.group(2)
        base_in_text = in_text_by_id.get(sid)
        if not base_in_text:
            return raw_token
        src = source_by_id.get(sid)
        is_cyrillic = bool(
            src and (_is_cyrillic_text(src.title) or (src.language or "").lower() == "uk")
        )
        return _insert_page_locator(base_in_text, locator, is_cyrillic, style)

    resolved_texts = [RAW_CITATION_BLOCK_RE.sub(_replace_match, text or "") for text in markdown_texts]
    return resolved_texts, bibliography
