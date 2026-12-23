import io
from pathlib import Path

import pymupdf as fitz
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker


def _make_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_docx_bytes(text: str) -> bytes:
    doc = DocxDocument()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_document_upload_extract_preview_and_delete(test_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _session_factory, storage_dir = test_env
    project = client.post("/api/v1/projects", json={"title": "Docs Test"}).json()
    pid = project["id"]

    # 1. PDF upload
    pdf_bytes = _make_pdf_bytes("Academic Paper Methodology Section")
    pdf_resp = client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("methodology.pdf", pdf_bytes, "application/pdf")},
    )
    assert pdf_resp.status_code == 201
    pdf_doc = pdf_resp.json()
    assert pdf_doc["file_type"] == "pdf"
    assert "Methodology" in pdf_doc["text_preview"]

    # 2. DOCX upload
    docx_bytes = _make_docx_bytes("Literature Review Findings")
    docx_resp = client.post(
        f"/api/v1/projects/{pid}/documents",
        files={
            "file": (
                "review.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert docx_resp.status_code == 201
    assert "Literature Review Findings" in docx_resp.json()["text_preview"]

    # 3. TXT upload with Ukrainian/Cyrillic text
    txt_bytes = "Дослідження методів машинного навчання.".encode("utf-8")
    txt_resp = client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("abstract_uk.txt", txt_bytes, "text/plain")},
    )
    assert txt_resp.status_code == 201
    txt_id = txt_resp.json()["id"]

    # List documents
    listed = client.get(f"/api/v1/projects/{pid}/documents")
    assert listed.status_code == 200
    assert len(listed.json()) == 3

    # Full preview endpoint
    preview = client.get(f"/api/v1/projects/{pid}/documents/{txt_id}")
    assert preview.status_code == 200
    assert preview.json()["extracted_text"] == "Дослідження методів машинного навчання."

    # Delete one document and verify disk cleanup
    upload_dir = storage_dir / "uploads" / pid
    assert len(list(upload_dir.iterdir())) == 3
    del_resp = client.delete(f"/api/v1/projects/{pid}/documents/{txt_id}")
    assert del_resp.status_code == 204
    assert len(list(upload_dir.iterdir())) == 2
    assert client.get(f"/api/v1/projects/{pid}/documents/{txt_id}").status_code == 404


def test_document_validation_rejects_invalid_and_oversized_files(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    client, _session_factory, _storage_dir = test_env
    project = client.post("/api/v1/projects", json={"title": "Validation Test"}).json()
    pid = project["id"]

    # Disallowed extension
    bad_ext = client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400
    assert bad_ext.json()["code"] == "unsupported_file_type"

    # Spoofed PDF header
    spoofed_pdf = client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("fake.pdf", b"not a real pdf header", "application/pdf")},
    )
    assert spoofed_pdf.status_code == 400
    assert spoofed_pdf.json()["code"] == "invalid_file_content"

    # Oversized upload (simulate 1 MB limit via settings override)
    from app.services.file_service import get_settings as orig_get_settings

    base_settings = orig_get_settings()
    small_settings = base_settings.model_copy(update={"max_upload_size_mb": 1})
    monkeypatch.setattr("app.services.file_service.get_settings", lambda: small_settings)

    too_big = client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("huge.txt", b"a" * (1024 * 1024 + 64), "text/plain")},
    )
    assert too_big.status_code == 413
    assert too_big.json()["code"] == "file_too_large"
