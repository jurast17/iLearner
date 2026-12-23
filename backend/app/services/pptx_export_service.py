import io
import re
from pathlib import Path

from pptx import Presentation as PptxPresentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.presentation import Presentation, PresentationSlide
from app.models.source import ProjectSource
from app.models.writing import WritingDraft
from app.schemas.presentation import PresentationTheme, SlideContent
from app.services.citation_service import (
    RAW_CITATION_BLOCK_RE,
    CitationStyleKey,
    format_project_bibliography,
    resolve_citations_in_markdown,
)
from app.services.presentation_service import PRESENTATION_THEMES


def _hex_to_rgb(hex_color: str) -> RGBColor:
    clean = hex_color.lstrip("#")
    return RGBColor(int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16))


def _sanitize_filename(title: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_\-\u0400-\u04FF]+", "_", title).strip("_")
    return f"{slug[:64] or 'ilearner_deck'}.pptx"


def _apply_slide_background(slide, prs, bg_hex: str) -> None:
    rect = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(0),
        Inches(0),
        prs.slide_width,
        prs.slide_height,
    )
    rect.fill.solid()
    rect.fill.fore_color.rgb = _hex_to_rgb(bg_hex)
    rect.line.fill.background()


def _add_footer_and_number(
    slide,
    prs,
    deck_title: str,
    slide_order: int,
    palette: dict[str, str],
) -> None:
    footer_box = slide.shapes.add_textbox(
        Inches(0.65), Inches(6.95), Inches(10.5), Inches(0.35)
    )
    tf = footer_box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = deck_title
    run.font.name = palette["font_body"]
    run.font.size = Pt(10)
    run.font.color.rgb = _hex_to_rgb(palette["muted"])

    num_box = slide.shapes.add_textbox(
        Inches(11.6), Inches(6.95), Inches(1.1), Inches(0.35)
    )
    ntf = num_box.text_frame
    np = ntf.paragraphs[0]
    np.alignment = PP_ALIGN.RIGHT
    nrun = np.add_run()
    nrun.text = str(slide_order)
    nrun.font.name = palette["font_body"]
    nrun.font.size = Pt(10)
    nrun.font.bold = True
    nrun.font.color.rgb = _hex_to_rgb(palette["muted"])


def _add_header_bar(slide, title: str, palette: dict[str, str]) -> None:
    stripe = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(0),
        Inches(0),
        Inches(13.333),
        Inches(0.12),
    )
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = _hex_to_rgb(palette["accent"])
    stripe.line.fill.background()

    title_box = slide.shapes.add_textbox(
        Inches(0.65), Inches(0.38), Inches(12.0), Inches(0.85)
    )
    tf = title_box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = title
    run.font.name = palette["font_heading"]
    run.font.size = Pt(26)
    run.font.bold = True
    run.font.color.rgb = _hex_to_rgb(palette["primary"])


def _populate_bullet_frame(tf, items: list[str], palette: dict[str, str], font_size: int = 18) -> None:
    tf.word_wrap = True
    for idx, item in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(10)
        run = p.add_run()
        run.text = f"• {item}"
        run.font.name = palette["font_body"]
        run.font.size = Pt(font_size)
        run.font.color.rgb = _hex_to_rgb(palette["text"])


def _resolve_slide_strings(
    text: str,
    sources: list[ProjectSource],
    style: CitationStyleKey,
    include_citations: bool,
) -> str:
    if not text:
        return ""
    if not include_citations:
        return re.sub(r"\s{2,}", " ", RAW_CITATION_BLOCK_RE.sub("", text)).strip()
    resolved_list, _bib = resolve_citations_in_markdown(
        [text],
        sources,
        style=style,
        include_all_sources=True,
    )
    return resolved_list[0]


def export_presentation_to_pptx(db: Session, pres: Presentation) -> tuple[bytes, str]:
    """Render an editable 16:9 PowerPoint presentation with native shapes, charts, tables, and notes."""
    slides = list(
        db.execute(
            select(PresentationSlide)
            .where(PresentationSlide.presentation_id == pres.id)
            .order_by(PresentationSlide.slide_order.asc())
        )
        .scalars()
        .all()
    )
    sources = list(
        db.execute(
            select(ProjectSource)
            .where(ProjectSource.project_id == pres.project_id)
            .order_by(ProjectSource.created_at.asc())
        )
        .scalars()
        .all()
    )
    sources_by_id = {s.id: s for s in sources}

    style: CitationStyleKey = "dstu-8302-2015"
    if pres.draft_id:
        draft = db.get(WritingDraft, pres.draft_id)
        if draft and draft.citation_style in {"dstu-8302-2015", "apa-7", "mla", "chicago", "harvard"}:
            style = draft.citation_style  # type: ignore[assignment]

    formatted_bib = format_project_bibliography(sources, style=style)

    theme_key: PresentationTheme = (
        pres.theme if pres.theme in PRESENTATION_THEMES else "classic_navy"  # type: ignore[assignment]
    )
    palette = PRESENTATION_THEMES[theme_key]

    prs = PptxPresentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    for slide_row in slides:
        ppt_slide = prs.slides.add_slide(blank_layout)
        _apply_slide_background(ppt_slide, prs, palette["background"])

        content = SlideContent.model_validate(slide_row.content_json or {})
        resolve = lambda s: _resolve_slide_strings(
            s, sources, style, pres.include_citations
        )
        title_text = resolve(slide_row.title)
        layout = slide_row.layout_type

        if layout == "title" and slide_row.slide_order == 1:
            # Hero Title Slide
            _apply_slide_background(ppt_slide, prs, palette["primary"])
            accent_bar = ppt_slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(0.85), Inches(2.25), Inches(1.4), Inches(0.08)
            )
            accent_bar.fill.solid()
            accent_bar.fill.fore_color.rgb = _hex_to_rgb(palette["accent"])
            accent_bar.line.fill.background()

            tbox = ppt_slide.shapes.add_textbox(Inches(0.85), Inches(2.5), Inches(11.6), Inches(1.8))
            ttf = tbox.text_frame
            ttf.word_wrap = True
            tp = ttf.paragraphs[0]
            trun = tp.add_run()
            trun.text = title_text
            trun.font.name = palette["font_heading"]
            trun.font.size = Pt(38)
            trun.font.bold = True
            trun.font.color.rgb = RGBColor(255, 255, 255)

            subtitle_val = resolve(content.subtitle or "")
            if not subtitle_val and content.bullets:
                subtitle_val = resolve(" • ".join(content.bullets[:2]))
            if subtitle_val:
                sbox = ppt_slide.shapes.add_textbox(Inches(0.85), Inches(4.5), Inches(11.2), Inches(1.2))
                stf = sbox.text_frame
                stf.word_wrap = True
                sp = stf.paragraphs[0]
                srun = sp.add_run()
                srun.text = subtitle_val
                srun.font.name = palette["font_body"]
                srun.font.size = Pt(20)
                srun.font.color.rgb = RGBColor(226, 232, 240)

        else:
            _add_header_bar(ppt_slide, title_text, palette)

            if layout == "two_column":
                for col_idx, col_items in enumerate((content.left_column, content.right_column)):
                    left_pos = Inches(0.65) if col_idx == 0 else Inches(6.85)
                    card = ppt_slide.shapes.add_shape(
                        MSO_SHAPE.ROUNDED_RECTANGLE, left_pos, Inches(1.45), Inches(5.8), Inches(5.15)
                    )
                    card.fill.solid()
                    card.fill.fore_color.rgb = _hex_to_rgb(palette["surface"])
                    card.line.color.rgb = _hex_to_rgb(palette["accent"])
                    box = ppt_slide.shapes.add_textbox(left_pos + Inches(0.25), Inches(1.7), Inches(5.3), Inches(4.65))
                    _populate_bullet_frame(box.text_frame, [resolve(b) for b in col_items], palette, font_size=17)

            elif layout == "table" and content.table_headers and content.table_rows:
                rows_total = len(content.table_rows) + 1
                cols_total = len(content.table_headers)
                table_shape = ppt_slide.shapes.add_table(
                    rows_total, cols_total, Inches(0.65), Inches(1.45), Inches(12.0), Inches(4.8)
                )
                tbl = table_shape.table
                for c_idx, header_txt in enumerate(content.table_headers):
                    cell = tbl.cell(0, c_idx)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = _hex_to_rgb(palette["primary"])
                    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                    p = cell.text_frame.paragraphs[0]
                    run = p.add_run()
                    run.text = resolve(header_txt)
                    run.font.name = palette["font_body"]
                    run.font.size = Pt(14)
                    run.font.bold = True
                    run.font.color.rgb = RGBColor(255, 255, 255)

                for r_idx, row_vals in enumerate(content.table_rows, start=1):
                    for c_idx in range(cols_total):
                        val = row_vals[c_idx] if c_idx < len(row_vals) else ""
                        cell = tbl.cell(r_idx, c_idx)
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = _hex_to_rgb(
                            palette["surface"] if r_idx % 2 == 1 else palette["background"]
                        )
                        p = cell.text_frame.paragraphs[0]
                        run = p.add_run()
                        run.text = resolve(val)
                        run.font.name = palette["font_body"]
                        run.font.size = Pt(13)
                        run.font.color.rgb = _hex_to_rgb(palette["text"])

            elif (
                layout == "chart"
                and content.chart_categories
                and content.chart_series
                and all(len(s.values) == len(content.chart_categories) for s in content.chart_series)
            ):
                chart_data = CategoryChartData()
                chart_data.categories = content.chart_categories
                for series in content.chart_series:
                    chart_data.add_series(series.name, tuple(series.values))

                chart_kind_map = {
                    "bar": XL_CHART_TYPE.BAR_CLUSTERED,
                    "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
                    "line": XL_CHART_TYPE.LINE_MARKERS,
                    "pie": XL_CHART_TYPE.PIE,
                }
                xl_type = chart_kind_map.get(content.chart_type or "column", XL_CHART_TYPE.COLUMN_CLUSTERED)
                chart_frame = ppt_slide.shapes.add_chart(
                    xl_type, Inches(0.85), Inches(1.45), Inches(11.6), Inches(5.1), chart_data
                )
                chart = chart_frame.chart
                chart.has_legend = len(content.chart_series) > 1 or xl_type == XL_CHART_TYPE.PIE

            elif layout == "key_takeaway":
                panel = ppt_slide.shapes.add_shape(
                    MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.95), Inches(2.0), Inches(11.4), Inches(3.6)
                )
                panel.fill.solid()
                panel.fill.fore_color.rgb = _hex_to_rgb(palette["surface"])
                panel.line.color.rgb = _hex_to_rgb(palette["accent"])
                highlight = resolve(content.takeaway_highlight or (content.bullets[0] if content.bullets else title_text))
                hbox = ppt_slide.shapes.add_textbox(Inches(1.4), Inches(2.35), Inches(10.5), Inches(2.8))
                htf = hbox.text_frame
                htf.word_wrap = True
                hp = htf.paragraphs[0]
                hp.alignment = PP_ALIGN.CENTER
                hrun = hp.add_run()
                hrun.text = highlight
                hrun.font.name = palette["font_heading"]
                hrun.font.size = Pt(24)
                hrun.font.bold = True
                hrun.font.color.rgb = _hex_to_rgb(palette["primary"])

            elif layout == "references":
                ref_lines = [resolve(r) for r in content.references if r.strip()]
                if not ref_lines and formatted_bib.entries:
                    ref_lines = [f"{idx}. {entry.bibliography}" for idx, entry in enumerate(formatted_bib.entries, start=1)]
                box = ppt_slide.shapes.add_textbox(Inches(0.65), Inches(1.45), Inches(12.0), Inches(5.2))
                tf = box.text_frame
                tf.word_wrap = True
                for idx, ref_txt in enumerate(ref_lines[:10]):
                    p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
                    p.space_after = Pt(6)
                    run = p.add_run()
                    run.text = ref_txt
                    run.font.name = palette["font_body"]
                    run.font.size = Pt(13)
                    run.font.color.rgb = _hex_to_rgb(palette["text"])

            else:
                # Default: bullets / agenda / title-fallback
                items = [resolve(b) for b in content.bullets]
                if content.subtitle:
                    items = [resolve(content.subtitle), *items]
                box = ppt_slide.shapes.add_textbox(Inches(0.8), Inches(1.5), Inches(11.7), Inches(5.1))
                _populate_bullet_frame(box.text_frame, items or [title_text], palette, font_size=19)

            _add_footer_and_number(ppt_slide, prs, pres.title, slide_row.slide_order, palette)

        if pres.include_speaker_notes and slide_row.speaker_notes.strip():
            notes_slide = ppt_slide.notes_slide
            notes_slide.notes_text_frame.text = resolve(slide_row.speaker_notes)

    buf = io.BytesIO()
    prs.save(buf)
    pptx_bytes = buf.getvalue()

    filename = _sanitize_filename(pres.title)
    settings = get_settings()
    export_dir: Path = settings.resolved_storage_dir / "exports" / pres.project_id
    export_dir.mkdir(parents=True, exist_ok=True)
    (export_dir / filename).write_bytes(pptx_bytes)

    return pptx_bytes, filename
