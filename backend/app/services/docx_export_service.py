import io
import re
from datetime import datetime, timezone
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Mm, Pt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.project import Project
from app.models.source import ProjectSource
from app.models.university_profile import UniversityProfile
from app.models.writing import DraftSection, WritingDraft
from app.schemas.requirements import UniversityRules
from app.services.agent_orchestrator import audit_draft_citations
from app.services.citation_service import CitationStyleKey, resolve_citations_in_markdown
from app.utils.errors import AppError

_INLINE_TOKEN_RE = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)")


def _add_page_number_field(run) -> None:
    fld_char_begin = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls("w"))
    instr_text = parse_xml(r'<w:instrText %s xml:space="preserve"> PAGE </w:instrText>' % nsdecls("w"))
    fld_char_separate = parse_xml(r'<w:fldChar %s w:fldCharType="separate"/>' % nsdecls("w"))
    fld_char_end = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls("w"))
    run._r.append(fld_char_begin)
    run._r.append(instr_text)
    run._r.append(fld_char_separate)
    run._r.append(fld_char_end)


def _set_run_font(run, font_family: str, font_size_pt: float) -> None:
    run.font.name = font_family
    run.font.size = Pt(font_size_pt)
    rpr = run._r.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        rfonts.set(qn(f"w:{attr}"), font_family)


def _add_formatted_runs(paragraph, text: str, font_family: str, font_size_pt: float) -> None:
    parts = _INLINE_TOKEN_RE.split(text)
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            run = paragraph.add_run(part[2:-2])
            run.bold = True
            _set_run_font(run, font_family, font_size_pt)
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            run = paragraph.add_run(part[1:-1])
            run.italic = True
            _set_run_font(run, font_family, font_size_pt)
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            run = paragraph.add_run(part[1:-1])
            _set_run_font(run, font_family, font_size_pt)
        else:
            run = paragraph.add_run(part)
            _set_run_font(run, font_family, font_size_pt)


def _parse_table_block(lines: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for idx, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if idx == 1 and all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
            continue
        rows.append(cells)
    return rows


def _render_markdown_into_doc(
    doc: Document,
    markdown_text: str,
    *,
    font_family: str,
    font_size_pt: float,
    line_spacing: float,
    alignment: WD_ALIGN_PARAGRAPH,
) -> None:
    lines = (markdown_text or "").splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if not stripped:
            i += 1
            continue

        # Table block
        if stripped.startswith("|") and "|" in stripped[1:]:
            table_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i])
                i += 1
            parsed_rows = _parse_table_block(table_lines)
            if parsed_rows:
                col_count = max(len(r) for r in parsed_rows)
                table = doc.add_table(rows=len(parsed_rows), cols=col_count)
                table.style = "Table Grid"
                for r_idx, row_vals in enumerate(parsed_rows):
                    for c_idx in range(col_count):
                        cell_text = row_vals[c_idx] if c_idx < len(row_vals) else ""
                        cell_p = table.cell(r_idx, c_idx).paragraphs[0]
                        cell_p.paragraph_format.first_line_indent = Cm(0)
                        cell_p.paragraph_format.line_spacing = 1.15
                        run = cell_p.add_run(cell_text)
                        if r_idx == 0:
                            run.bold = True
                        _set_run_font(run, font_family, max(11.0, font_size_pt - 2))
            continue

        # Markdown subheading inside section
        if stripped.startswith("### "):
            p = doc.add_heading(level=3)
            p.paragraph_format.first_line_indent = Cm(0)
            r = p.add_run(stripped[4:].strip())
            r.bold = True
            _set_run_font(r, font_family, font_size_pt)
            i += 1
            continue
        if stripped.startswith("## "):
            p = doc.add_heading(level=2)
            p.paragraph_format.first_line_indent = Cm(0)
            r = p.add_run(stripped[3:].strip())
            r.bold = True
            _set_run_font(r, font_family, font_size_pt)
            i += 1
            continue

        # Bullet list item
        if stripped.startswith("- ") or stripped.startswith("* "):
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.line_spacing = line_spacing
            p.paragraph_format.first_line_indent = Cm(0)
            _add_formatted_runs(p, stripped[2:].strip(), font_family, font_size_pt)
            i += 1
            continue

        # Numbered list item
        num_match = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if num_match:
            p = doc.add_paragraph(style="List Number")
            p.paragraph_format.line_spacing = line_spacing
            p.paragraph_format.first_line_indent = Cm(0)
            _add_formatted_runs(p, num_match.group(1).strip(), font_family, font_size_pt)
            i += 1
            continue

        # Blockquote
        if stripped.startswith("> "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(1.5)
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.line_spacing = line_spacing
            _add_formatted_runs(p, stripped[2:].strip(), font_family, font_size_pt)
            for r in p.runs:
                r.italic = True
            i += 1
            continue

        # Normal paragraph (join consecutive non-blank plain lines)
        para_lines = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (
                not nxt
                or nxt.startswith("#")
                or nxt.startswith("- ")
                or nxt.startswith("* ")
                or nxt.startswith("> ")
                or nxt.startswith("|")
                or re.match(r"^\d+[.)]\s+", nxt)
            ):
                break
            para_lines.append(nxt)
            i += 1

        p = doc.add_paragraph()
        p.alignment = alignment
        p.paragraph_format.line_spacing = line_spacing
        p.paragraph_format.first_line_indent = Cm(1.25)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.space_before = Pt(0)
        _add_formatted_runs(p, " ".join(para_lines), font_family, font_size_pt)


def export_draft_to_docx(
    db: Session,
    draft: WritingDraft,
    *,
    citation_style: CitationStyleKey | None = None,
    include_all_sources: bool = False,
) -> tuple[bytes, str, Path]:
    """Compile a draft and its verified citations into a profile-compliant .docx file."""
    citation_check = audit_draft_citations(db, draft)
    if not citation_check.is_export_ready:
        bad_tokens = ", ".join(v.token for v in citation_check.violations[:5])
        raise AppError(
            f"Export blocked: draft contains unverified or invalid citation token(s): {bad_tokens}.",
            code="invalid_citations",
            status_code=400,
        )

    project = db.get(Project, draft.project_id)
    assert project is not None

    rules: UniversityRules | None = None
    institution_name: str | None = None
    if project.university_profile_id:
        profile = db.get(UniversityProfile, project.university_profile_id)
        if profile is not None:
            institution_name = profile.institution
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
    sections = list(
        db.execute(
            select(DraftSection)
            .where(DraftSection.draft_id == draft.id)
            .order_by(DraftSection.section_order.asc())
        )
        .scalars()
        .all()
    )

    active_style: CitationStyleKey = citation_style or draft.citation_style  # type: ignore[assignment]
    if active_style not in ("dstu-8302-2015", "apa-7", "mla", "chicago", "harvard"):
        active_style = "dstu-8302-2015"

    resolved_texts, bibliography = resolve_citations_in_markdown(
        [sec.content_markdown for sec in sections],
        sources,
        style=active_style,
        include_all_sources=include_all_sources,
    )

    # Typography & margin rules (Ukrainian standard defaults if omitted by profile)
    font_family = (rules.formatting.font_family if rules else None) or "Times New Roman"
    font_size_pt = float((rules.formatting.font_size_pt if rules else None) or 14.0)
    line_spacing = float((rules.formatting.line_spacing if rules else None) or 1.5)
    margins = rules.formatting.margins_mm if rules else None
    margin_top = float((margins.top if margins else None) or 20.0)
    margin_bottom = float((margins.bottom if margins else None) or 20.0)
    margin_left = float((margins.left if margins else None) or 30.0)
    margin_right = float((margins.right if margins else None) or 10.0)
    align_str = ((rules.formatting.alignment if rules else None) or "justify").lower()
    alignment = (
        WD_ALIGN_PARAGRAPH.LEFT
        if align_str == "left"
        else WD_ALIGN_PARAGRAPH.CENTER
        if align_str == "center"
        else WD_ALIGN_PARAGRAPH.JUSTIFY
    )

    doc = Document()

    # Configure base Normal style
    normal_style = doc.styles["Normal"]
    normal_style.font.name = font_family
    normal_style.font.size = Pt(font_size_pt)
    normal_style.paragraph_format.line_spacing = line_spacing
    normal_style.paragraph_format.first_line_indent = Cm(1.25)

    # Configure page setup & top-right page numbers (suppressed on title page)
    doc_section = doc.sections[0]
    doc_section.top_margin = Mm(margin_top)
    doc_section.bottom_margin = Mm(margin_bottom)
    doc_section.left_margin = Mm(margin_left)
    doc_section.right_margin = Mm(margin_right)
    doc_section.different_first_page_header_footer = True

    header_para = doc_section.header.paragraphs[0]
    header_para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header_para.paragraph_format.first_line_indent = Cm(0)
    page_run = header_para.add_run()
    _set_run_font(page_run, font_family, font_size_pt)
    _add_page_number_field(page_run)

    # Title page wrapper
    if institution_name:
        inst_p = doc.add_paragraph()
        inst_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        inst_p.paragraph_format.first_line_indent = Cm(0)
        inst_run = inst_p.add_run(institution_name.upper())
        inst_run.bold = True
        _set_run_font(inst_run, font_family, font_size_pt)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.first_line_indent = Cm(0)
    spacer.paragraph_format.space_before = Pt(72)

    mode_p = doc.add_paragraph()
    mode_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    mode_p.paragraph_format.first_line_indent = Cm(0)
    mode_run = mode_p.add_run(draft.writing_mode.replace("_", " ").upper())
    _set_run_font(mode_run, font_family, font_size_pt)

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.first_line_indent = Cm(0)
    title_p.paragraph_format.space_before = Pt(18)
    title_run = title_p.add_run(draft.title)
    title_run.bold = True
    _set_run_font(title_run, font_family, font_size_pt + 2)

    year_p = doc.add_paragraph()
    year_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    year_p.paragraph_format.first_line_indent = Cm(0)
    year_p.paragraph_format.space_before = Pt(120)
    year_run = year_p.add_run(str(datetime.now(timezone.utc).year))
    _set_run_font(year_run, font_family, font_size_pt)

    # Render ordered sections
    for idx, sec in enumerate(sections):
        h_level = 1 if sec.level <= 1 else 2
        heading_p = doc.add_heading(level=h_level)
        heading_p.paragraph_format.first_line_indent = Cm(0)
        if h_level == 1:
            heading_p.paragraph_format.page_break_before = True
            heading_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        else:
            heading_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        h_run = heading_p.add_run(sec.heading)
        h_run.bold = True
        _set_run_font(h_run, font_family, font_size_pt)

        body_md = resolved_texts[idx] if idx < len(resolved_texts) else sec.content_markdown
        _render_markdown_into_doc(
            doc,
            body_md,
            font_family=font_family,
            font_size_pt=font_size_pt,
            line_spacing=line_spacing,
            alignment=alignment,
        )

    # Terminal Bibliography section
    if bibliography.entries:
        bib_title = (
            "Список використаних джерел"
            if (active_style == "dstu-8302-2015" or project.language.lower() == "uk")
            else "References"
        )
        bib_heading = doc.add_heading(level=1)
        bib_heading.paragraph_format.page_break_before = True
        bib_heading.paragraph_format.first_line_indent = Cm(0)
        bib_heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
        bh_run = bib_heading.add_run(bib_title)
        bh_run.bold = True
        _set_run_font(bh_run, font_family, font_size_pt)

        for entry in bibliography.entries:
            bp = doc.add_paragraph()
            bp.alignment = alignment
            bp.paragraph_format.line_spacing = line_spacing
            bp.paragraph_format.first_line_indent = Cm(0)
            bp.paragraph_format.space_after = Pt(3)
            b_run = bp.add_run(entry.bibliography)
            _set_run_font(b_run, font_family, font_size_pt)

    buf = io.BytesIO()
    doc.save(buf)
    docx_bytes = buf.getvalue()

    settings = get_settings()
    export_dir = settings.resolved_storage_dir / "exports" / draft.project_id
    export_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe_slug = re.sub(r"[^A-Za-z0-9_\-]+", "_", draft.title).strip("_")[:60] or "ilearner_draft"
    download_filename = f"{safe_slug}.docx"
    archive_path = export_dir / f"{draft.id}_{ts}.docx"
    archive_path.write_bytes(docx_bytes)

    return docx_bytes, download_filename, archive_path
