import io
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker


def test_docx_export_profile_styling_citations_and_hallucination_block(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
) -> None:
    client, _session_factory, storage_dir = test_env

    project = client.post(
        "/api/v1/projects",
        json={"title": "Coursework Export Test", "academic_mode": "coursework", "language": "uk"},
    ).json()
    pid = project["id"]

    # Attach University Profile with specific margins and Times New Roman 14pt
    client.post(
        "/api/v1/profiles",
        json={
            "name": "DDPU Standard",
            "institution": "DDPU",
            "academic_mode": "coursework",
            "rules": {
                "formatting": {
                    "font_family": "Times New Roman",
                    "font_size_pt": 14,
                    "line_spacing": 1.5,
                    "margins_mm": {"top": 20, "bottom": 20, "left": 30, "right": 10},
                    "alignment": "justify",
                },
                "citation_style": "dstu-8302-2015",
            },
            "attach_to_project_id": pid,
        },
    )

    s1 = client.post(
        f"/api/v1/projects/{pid}/sources",
        json={
            "doi": "10.1000/uk-doc",
            "title": "Методологія наукових досліджень",
            "authors": [{"family": "Шевченко", "given": "Тарас"}],
            "publication_year": 2024,
            "venue": "Науковий вісник",
            "language": "uk",
            "is_verified": True,
            "verification_source": "openalex",
        },
    ).json()

    draft = client.post(
        f"/api/v1/projects/{pid}/drafts",
        json={"title": "Exportable Coursework", "writing_mode": "coursework", "citation_style": "dstu-8302-2015"},
    ).json()
    draft_id = draft["id"]

    outline = client.put(
        f"/api/v1/drafts/{draft_id}/outline",
        json={
            "sections": [
                {"heading": "Вступ", "level": 1, "target_words": 200, "mapped_source_ids": [s1["id"]]},
                {"heading": "1.1 Теоретичний аналіз", "level": 2, "target_words": 300, "mapped_source_ids": [s1["id"]]},
            ]
        },
    ).json()
    sec1_id = outline["sections"][0]["id"]
    sec2_id = outline["sections"][1]["id"]

    # Put a hallucinated token in sec1 first -> export MUST fail with 400
    client.patch(
        f"/api/v1/sections/{sec1_id}",
        json={"content_markdown": "Claim with bad citation [@nonexistent-source]."},
    )
    blocked_check = client.get(f"/api/v1/drafts/{draft_id}/citation-check").json()
    assert blocked_check["is_export_ready"] is False
    blocked_export = client.post(f"/api/v1/drafts/{draft_id}/export/docx", json={})
    assert blocked_export.status_code == 400
    assert blocked_export.json()["code"] == "invalid_citations"

    # Replace with valid citation tokens, markdown formatting, and table
    client.patch(
        f"/api/v1/sections/{sec1_id}",
        json={"content_markdown": f"Актуальність теми підтверджена дослідженням [@{s1['id']}, с. 12]."},
    )
    client.patch(
        f"/api/v1/sections/{sec2_id}",
        json={
            "content_markdown": (
                f"**Ключовий висновок** спирається на джерело [@{s1['id']}].\n\n"
                "| Показник | Значення |\n| --- | --- |\n| Точність | 95% |"
            )
        },
    )

    ready_check = client.get(f"/api/v1/drafts/{draft_id}/citation-check").json()
    assert ready_check["is_export_ready"] is True
    assert ready_check["valid_cited_source_ids"] == [s1["id"]]

    # Export in DSTU 8302:2015
    export_resp = client.post(f"/api/v1/drafts/{draft_id}/export/docx", json={"citation_style": "dstu-8302-2015"})
    assert export_resp.status_code == 200
    assert (
        export_resp.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    # Verify archived copy exists on disk
    exports_dir = storage_dir / "exports" / pid
    assert exports_dir.exists()
    assert len(list(exports_dir.glob("*.docx"))) == 1

    # Parse generated .docx XML via python-docx
    doc = Document(io.BytesIO(export_resp.content))
    sec0 = doc.sections[0]
    assert round(sec0.top_margin.mm) == 20
    assert round(sec0.bottom_margin.mm) == 20
    assert round(sec0.left_margin.mm) == 30
    assert round(sec0.right_margin.mm) == 10
    assert sec0.different_first_page_header_footer is True
    assert doc.styles["Normal"].font.name == "Times New Roman"
    assert round(doc.styles["Normal"].font.size.pt) == 14

    all_text = "\n".join(p.text for p in doc.paragraphs)
    assert "[1, с. 12]" in all_text
    assert "[1]" in all_text
    assert "Список використаних джерел" in all_text
    assert "Шевченко Т. Методологія наукових досліджень." in all_text
    assert len(doc.tables) == 1
    assert doc.tables[0].cell(1, 0).text == "Точність"

    # Export dynamically in APA 7 without mutating draft text
    apa_resp = client.post(f"/api/v1/drafts/{draft_id}/export/docx", json={"citation_style": "apa-7"})
    assert apa_resp.status_code == 200
    apa_doc = Document(io.BytesIO(apa_resp.content))
    apa_text = "\n".join(p.text for p in apa_doc.paragraphs)
    assert "(Шевченко, 2024, p. 12)" in apa_text
    assert "Список використаних джерел" in apa_text or "References" in apa_text
