import io
import shutil
import uuid
import zipfile
from pathlib import Path

import pymupdf as fitz
from docx import Document as DocxDocument
from fastapi import UploadFile

from app.config import get_settings
from app.utils.errors import AppError

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
EXTENSION_TO_TYPE = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
}


async def read_and_validate_upload(file: UploadFile) -> tuple[str, str, bytes]:
    """Validate file extension, size limit, and magic/content headers."""
    settings = get_settings()
    original_name = Path(file.filename or "").name.strip()
    if not original_name:
        raise AppError("Uploaded file must have a valid filename.", code="invalid_filename", status_code=400)

    ext = Path(original_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise AppError(
            f"Unsupported file type '{ext}'. Allowed types: .pdf, .docx, .txt.",
            code="unsupported_file_type",
            status_code=400,
        )

    max_bytes = settings.max_upload_size_bytes
    chunks: list[bytes] = []
    total_size = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_bytes:
            raise AppError(
                f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
                code="file_too_large",
                status_code=413,
            )
        chunks.append(chunk)

    data = b"".join(chunks)
    if total_size == 0:
        raise AppError("Uploaded file is empty.", code="empty_file", status_code=400)

    file_type = EXTENSION_TO_TYPE[ext]
    _validate_magic_bytes(file_type, data)
    return original_name, file_type, data


def _validate_magic_bytes(file_type: str, data: bytes) -> None:
    if file_type == "pdf":
        if not data.lstrip().startswith(b"%PDF-"):
            raise AppError("Invalid PDF file header.", code="invalid_file_content", status_code=400)
    elif file_type == "docx":
        if not data.startswith(b"PK\x03\x04"):
            raise AppError("Invalid DOCX archive header.", code="invalid_file_content", status_code=400)
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
                if "word/document.xml" not in names and "[Content_Types].xml" not in names:
                    raise AppError("Archive is not a valid DOCX document.", code="invalid_file_content", status_code=400)
        except zipfile.BadZipFile as exc:
            raise AppError("Corrupted DOCX archive.", code="invalid_file_content", status_code=400) from exc
    elif file_type == "txt":
        if b"\x00" in data[:8192]:
            raise AppError("Binary content is not allowed in .txt uploads.", code="invalid_file_content", status_code=400)


def extract_text_from_bytes(file_type: str, data: bytes) -> str:
    """Extract readable text from PDF, DOCX, or TXT bytes."""
    if file_type == "pdf":
        parts: list[str] = []
        with fitz.open(stream=data, filetype="pdf") as pdf_doc:
            for page in pdf_doc:
                text = page.get_text("text").strip()
                if text:
                    parts.append(text)
        return "\n\n".join(parts).strip()

    if file_type == "docx":
        doc = DocxDocument(io.BytesIO(data))
        parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n\n".join(parts).strip()

    if file_type == "txt":
        for encoding in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
            try:
                return data.decode(encoding).strip()
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace").strip()

    raise AppError(f"Unsupported file type: {file_type}", code="unsupported_file_type", status_code=400)


def save_uploaded_file(project_id: str, file_type: str, data: bytes) -> str:
    """Persist uploaded bytes under storage/uploads/{project_id}/{uuid}.{ext}."""
    settings = get_settings()
    project_dir = settings.uploads_dir / project_id
    project_dir.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid.uuid4()}.{file_type}"
    target_path = project_dir / stored_filename
    target_path.write_bytes(data)
    return stored_filename


def delete_stored_file(project_id: str, stored_filename: str) -> None:
    """Remove a single stored upload from disk."""
    settings = get_settings()
    target_path = settings.uploads_dir / project_id / stored_filename
    if target_path.exists():
        target_path.unlink(missing_ok=True)


def delete_project_storage(project_id: str) -> None:
    """Remove all stored files for a project."""
    settings = get_settings()
    project_dir = settings.uploads_dir / project_id
    if project_dir.exists():
        shutil.rmtree(project_dir, ignore_errors=True)
