import io
import json
import re
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.chat import ChatMessage
from app.models.document import ProjectDocument
from app.models.presentation import Presentation, PresentationSlide
from app.models.project import Project
from app.models.provider import AIProvider
from app.models.research_provider import ResearchProviderConfig
from app.models.source import ProjectSource
from app.models.university_profile import UniversityProfile
from app.models.verification import VerificationReport
from app.models.writing import AgentRun, DraftSection, SectionVersion, WritingDraft
from app.schemas.system import (
    RestoreBackupResponse,
    StorageRecordCounts,
    SystemDiagnosticsResponse,
)
from app.utils.errors import AppError

BACKUP_FORMAT_FULL = "ilearner-full-backup"
BACKUP_FORMAT_PROJECT = "ilearner-project-bundle"
MAX_ARCHIVE_BYTES = 250 * 1024 * 1024

_CITATION_TOKEN_RE = re.compile(r"\[@([A-Za-z0-9\-_]+)")


def _parse_iso_dt(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _get_sqlite_db_path(db: Session) -> Path:
    bind = db.get_bind()
    url = getattr(bind, "url", None)
    db_name = getattr(url, "database", None) if url is not None else None
    if not db_name or db_name == ":memory:" or str(db_name).startswith("file:"):
        raise AppError(
            "Local file-based SQLite database is required for backup/restore.",
            code="unsupported_database_backend",
            status_code=400,
        )
    return Path(str(db_name)).resolve()


def _dir_size_bytes(directory: Path) -> int:
    if not directory.exists():
        return 0
    total = 0
    for item in directory.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                continue
    return total


def _validate_archive_member(name: str) -> PurePosixPath:
    if not name or name.startswith("/") or name.startswith("\\"):
        raise AppError("Invalid archive entry path.", code="invalid_backup_archive", status_code=400)
    normalized = name.replace("\\", "/")
    posix = PurePosixPath(normalized)
    if posix.is_absolute() or any(part == ".." for part in posix.parts):
        raise AppError("Unsafe archive path traversal detected.", code="invalid_backup_archive", status_code=400)
    if posix.parts and ":" in posix.parts[0]:
        raise AppError("Invalid drive prefix in archive entry.", code="invalid_backup_archive", status_code=400)
    return posix


def _sqlite_hot_copy(src_path: Path, dst_path: Path) -> None:
    src_conn = sqlite3.connect(str(src_path))
    try:
        dst_conn = sqlite3.connect(str(dst_path))
        try:
            src_conn.backup(dst_conn)
            dst_conn.commit()
        finally:
            dst_conn.close()
    finally:
        src_conn.close()


def _remap_citations_in_text(text: str, source_map: dict[str, str]) -> str:
    if not text or not source_map:
        return text

    def _sub(match: re.Match[str]) -> str:
        old_id = match.group(1)
        new_id = source_map.get(old_id, old_id)
        return f"[@{new_id}"

    return _CITATION_TOKEN_RE.sub(_sub, text)


def _remap_citations_in_json(obj: Any, source_map: dict[str, str]) -> Any:
    if isinstance(obj, str):
        return _remap_citations_in_text(obj, source_map)
    if isinstance(obj, list):
        return [_remap_citations_in_json(item, source_map) for item in obj]
    if isinstance(obj, dict):
        return {k: _remap_citations_in_json(v, source_map) for k, v in obj.items()}
    return obj


def _slugify_filename(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw.strip()).strip("._")
    return (cleaned[:48] or "ilearner_project").lower()


def get_system_diagnostics(db: Session) -> SystemDiagnosticsResponse:
    """Return local app version, storage usage breakdown, record counts, and provider summary."""
    settings = get_settings()
    db_path = _get_sqlite_db_path(db)
    db_size = db_path.stat().st_size if db_path.exists() else 0
    uploads_size = _dir_size_bytes(settings.uploads_dir)
    exports_size = _dir_size_bytes(settings.resolved_storage_dir / "exports")

    counts = StorageRecordCounts(
        projects=int(db.scalar(select(func.count(Project.id))) or 0),
        documents=int(db.scalar(select(func.count(ProjectDocument.id))) or 0),
        sources=int(db.scalar(select(func.count(ProjectSource.id))) or 0),
        university_profiles=int(db.scalar(select(func.count(UniversityProfile.id))) or 0),
        writing_drafts=int(db.scalar(select(func.count(WritingDraft.id))) or 0),
        draft_sections=int(db.scalar(select(func.count(DraftSection.id))) or 0),
        verification_reports=int(db.scalar(select(func.count(VerificationReport.id))) or 0),
        presentations=int(db.scalar(select(func.count(Presentation.id))) or 0),
        presentation_slides=int(db.scalar(select(func.count(PresentationSlide.id))) or 0),
    )

    ai_providers = [
        p.provider_name
        for p in db.execute(select(AIProvider).order_by(AIProvider.provider_name)).scalars().all()
        if p.is_active and p.provider_name == "antigravity"
    ]
    research_providers = [
        rp.provider_name
        for rp in db.execute(
            select(ResearchProviderConfig).order_by(ResearchProviderConfig.provider_name)
        )
        .scalars()
        .all()
        if rp.is_active and (bool(rp.encrypted_api_key) or bool(rp.contact_email))
    ]

    return SystemDiagnosticsResponse(
        app_version=settings.app_version,
        database_size_bytes=db_size,
        uploads_size_bytes=uploads_size,
        exports_size_bytes=exports_size,
        total_storage_bytes=db_size + uploads_size + exports_size,
        counts=counts,
        configured_ai_providers=ai_providers,
        configured_research_providers=research_providers,
    )


def create_full_backup_zip(
    db: Session,
    *,
    include_encrypted_keys: bool = False,
) -> tuple[bytes, str]:
    """Create a consistent SQLite + uploads ZIP archive, stripping encrypted API keys by default."""
    settings = get_settings()
    db_path = _get_sqlite_db_path(db)
    if not db_path.exists():
        raise AppError("SQLite database file not found.", code="db_not_found", status_code=404)

    db.flush()
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"ilearner_backup_{ts}.zip"

    with tempfile.TemporaryDirectory() as tmp_dir:
        snapshot_path = Path(tmp_dir) / "ilearner.db"
        _sqlite_hot_copy(db_path, snapshot_path)

        if not include_encrypted_keys:
            conn = sqlite3.connect(str(snapshot_path))
            try:
                tables = {
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                if "ai_providers" in tables:
                    conn.execute("UPDATE ai_providers SET encrypted_api_key = NULL")
                if "research_provider_configs" in tables:
                    conn.execute("UPDATE research_provider_configs SET encrypted_api_key = NULL")
                conn.commit()
            finally:
                conn.close()

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            manifest = {
                "format": BACKUP_FORMAT_FULL,
                "version": settings.app_version,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "include_encrypted_keys": include_encrypted_keys,
            }
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            zf.write(snapshot_path, arcname="ilearner.db")

            uploads_dir = settings.uploads_dir
            if uploads_dir.exists():
                for file_path in sorted(uploads_dir.rglob("*")):
                    if file_path.is_file():
                        rel = file_path.relative_to(uploads_dir).as_posix()
                        zf.write(file_path, arcname=f"uploads/{rel}")

        return buf.getvalue(), filename


def restore_full_backup_zip(db: Session, zip_bytes: bytes) -> RestoreBackupResponse:
    """Validate an archive, create a safety snapshot of live DB, and restore SQLite + uploads."""
    settings = get_settings()
    if len(zip_bytes) > MAX_ARCHIVE_BYTES:
        raise AppError("Backup archive exceeds maximum size.", code="file_too_large", status_code=413)

    db_path = _get_sqlite_db_path(db)
    bind = db.get_bind()

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as archive:
                members = archive.infolist()
                for member in members:
                    _validate_archive_member(member.filename)

                if "ilearner.db" not in archive.namelist():
                    raise AppError(
                        "Backup archive does not contain ilearner.db.",
                        code="invalid_backup_archive",
                        status_code=400,
                    )

                extracted_db = tmp_root / "restored.db"
                extracted_db.write_bytes(archive.read("ilearner.db"))

                check_conn = sqlite3.connect(str(extracted_db))
                try:
                    integrity = check_conn.execute("PRAGMA integrity_check").fetchone()
                    if not integrity or integrity[0] != "ok":
                        raise AppError(
                            "Backup database failed SQLite integrity check.",
                            code="invalid_backup_archive",
                            status_code=400,
                        )
                    tables = {
                        row[0]
                        for row in check_conn.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        ).fetchall()
                    }
                    if "projects" not in tables:
                        raise AppError(
                            "Backup database is missing required iLearner tables.",
                            code="invalid_backup_archive",
                            status_code=400,
                        )
                finally:
                    check_conn.close()

                # Stage uploads into temp before mutating live filesystem
                staged_uploads = tmp_root / "uploads"
                staged_uploads.mkdir(parents=True, exist_ok=True)
                restored_files = 0
                for member in members:
                    if member.is_dir():
                        continue
                    rel_posix = _validate_archive_member(member.filename)
                    if rel_posix.parts and rel_posix.parts[0] == "uploads" and len(rel_posix.parts) > 1:
                        sub_rel = Path(*rel_posix.parts[1:])
                        target = staged_uploads / sub_rel
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(archive.read(member.filename))
                        restored_files += 1

            # Create automatic pre-restore safety snapshot before overwriting live DB
            backups_dir = settings.resolved_storage_dir / "backups"
            backups_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            safety_filename = f"pre_restore_{ts}.db"
            safety_path = backups_dir / safety_filename
            if db_path.exists():
                _sqlite_hot_copy(db_path, safety_path)

            # Release ORM/engine connections cleanly on Windows before overwriting SQLite DB
            db.close()
            if isinstance(bind, Engine):
                bind.dispose()

            _sqlite_hot_copy(extracted_db, db_path)

            # Swap restored uploads directory safely
            uploads_dir = settings.uploads_dir
            if uploads_dir.exists():
                shutil.rmtree(uploads_dir, ignore_errors=True)
            shutil.copytree(staged_uploads, uploads_dir, dirs_exist_ok=True)

            restored_db_size = db_path.stat().st_size if db_path.exists() else 0
            return RestoreBackupResponse(
                ok=True,
                message="Backup restored successfully.",
                safety_snapshot_filename=safety_filename,
                restored_files_count=restored_files,
                restored_db_size_bytes=restored_db_size,
            )
    except AppError:
        raise
    except zipfile.BadZipFile as exc:
        raise AppError("Invalid or corrupted ZIP archive.", code="invalid_backup_archive", status_code=400) from exc


def export_project_bundle_zip(db: Session, project: Project) -> tuple[bytes, str]:
    """Export one project (including profile, docs, sources, drafts, diagnostics, decks) with zero API keys."""
    settings = get_settings()
    profile = (
        db.get(UniversityProfile, project.university_profile_id)
        if project.university_profile_id
        else None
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
    sources = list(
        db.execute(
            select(ProjectSource)
            .where(ProjectSource.project_id == project.id)
            .order_by(ProjectSource.created_at.asc())
        )
        .scalars()
        .all()
    )
    chat_messages = list(
        db.execute(
            select(ChatMessage)
            .where(ChatMessage.project_id == project.id)
            .order_by(ChatMessage.created_at.asc())
        )
        .scalars()
        .all()
    )
    drafts = list(
        db.execute(
            select(WritingDraft)
            .where(WritingDraft.project_id == project.id)
            .order_by(WritingDraft.created_at.asc())
        )
        .scalars()
        .all()
    )

    draft_payloads: list[dict[str, Any]] = []
    for draft in drafts:
        sections = list(
            db.execute(
                select(DraftSection)
                .where(DraftSection.draft_id == draft.id)
                .order_by(DraftSection.section_order.asc())
            )
            .scalars()
            .all()
        )
        section_payloads: list[dict[str, Any]] = []
        for sec in sections:
            versions = list(
                db.execute(
                    select(SectionVersion)
                    .where(SectionVersion.section_id == sec.id)
                    .order_by(SectionVersion.version_number.asc())
                )
                .scalars()
                .all()
            )
            section_payloads.append(
                {
                    "id": sec.id,
                    "section_order": sec.section_order,
                    "heading": sec.heading,
                    "level": sec.level,
                    "instructions": sec.instructions,
                    "target_words": sec.target_words,
                    "mapped_source_ids_json": list(sec.mapped_source_ids_json or []),
                    "content_markdown": sec.content_markdown,
                    "word_count": sec.word_count,
                    "current_cycle": sec.current_cycle,
                    "status": sec.status,
                    "updated_at": sec.updated_at.isoformat(),
                    "versions": [
                        {
                            "version_number": v.version_number,
                            "content_markdown": v.content_markdown,
                            "change_summary": v.change_summary,
                            "created_by": v.created_by,
                            "created_at": v.created_at.isoformat(),
                        }
                        for v in versions
                    ],
                }
            )

        runs = list(
            db.execute(
                select(AgentRun)
                .where(AgentRun.draft_id == draft.id)
                .order_by(AgentRun.created_at.asc())
            )
            .scalars()
            .all()
        )
        draft_payloads.append(
            {
                "id": draft.id,
                "title": draft.title,
                "writing_mode": draft.writing_mode,
                "citation_style": draft.citation_style,
                "outline_json": draft.outline_json or {},
                "status": draft.status,
                "max_revision_cycles": draft.max_revision_cycles,
                "created_at": draft.created_at.isoformat(),
                "updated_at": draft.updated_at.isoformat(),
                "sections": section_payloads,
                "agent_runs": [
                    {
                        "section_id": r.section_id,
                        "agent_role": r.agent_role,
                        "cycle_number": r.cycle_number,
                        "model_used": r.model_used,
                        "structured_output_json": r.structured_output_json,
                        "prompt_tokens": r.prompt_tokens,
                        "completion_tokens": r.completion_tokens,
                        "estimated_cost_usd": r.estimated_cost_usd,
                        "created_at": r.created_at.isoformat(),
                    }
                    for r in runs
                ],
            }
        )

    reports = list(
        db.execute(
            select(VerificationReport)
            .where(VerificationReport.project_id == project.id)
            .order_by(VerificationReport.created_at.asc())
        )
        .scalars()
        .all()
    )
    presentations = list(
        db.execute(
            select(Presentation)
            .where(Presentation.project_id == project.id)
            .order_by(Presentation.created_at.asc())
        )
        .scalars()
        .all()
    )

    pres_payloads: list[dict[str, Any]] = []
    for pres in presentations:
        slides = list(
            db.execute(
                select(PresentationSlide)
                .where(PresentationSlide.presentation_id == pres.id)
                .order_by(PresentationSlide.slide_order.asc())
            )
            .scalars()
            .all()
        )
        pres_payloads.append(
            {
                "draft_id": pres.draft_id,
                "title": pres.title,
                "presentation_type": pres.presentation_type,
                "language": pres.language,
                "theme": pres.theme,
                "content_density": pres.content_density,
                "target_slide_count": pres.target_slide_count,
                "include_speaker_notes": pres.include_speaker_notes,
                "include_citations": pres.include_citations,
                "status": pres.status,
                "created_at": pres.created_at.isoformat(),
                "updated_at": pres.updated_at.isoformat(),
                "slides": [
                    {
                        "slide_order": sl.slide_order,
                        "layout_type": sl.layout_type,
                        "title": sl.title,
                        "content_json": sl.content_json or {},
                        "speaker_notes": sl.speaker_notes,
                        "mapped_source_ids_json": list(sl.mapped_source_ids_json or []),
                        "warnings_json": list(sl.warnings_json or []),
                        "updated_at": sl.updated_at.isoformat(),
                    }
                    for sl in slides
                ],
            }
        )

    bundle = {
        "manifest": {
            "format": BACKUP_FORMAT_PROJECT,
            "version": settings.app_version,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "keys_included": False,
        },
        "project": {
            "title": project.title,
            "description": project.description,
            "academic_mode": project.academic_mode,
            "language": project.language,
            "created_at": project.created_at.isoformat(),
            "updated_at": project.updated_at.isoformat(),
        },
        "university_profile": (
            {
                "name": profile.name,
                "institution": profile.institution,
                "academic_mode": profile.academic_mode,
                "source_document_id": profile.source_document_id,
                "rules_json": profile.rules_json or {},
                "confidence_map_json": profile.confidence_map_json or {},
                "is_reusable_template": profile.is_reusable_template,
            }
            if profile
            else None
        ),
        "documents": [
            {
                "id": d.id,
                "original_filename": d.original_filename,
                "stored_filename": d.stored_filename,
                "file_type": d.file_type,
                "file_size_bytes": d.file_size_bytes,
                "extracted_text": d.extracted_text,
                "uploaded_at": d.uploaded_at.isoformat(),
            }
            for d in documents
        ],
        "sources": [
            {
                "id": s.id,
                "doi": s.doi,
                "openalex_id": s.openalex_id,
                "title": s.title,
                "authors_json": s.authors_json or [],
                "publication_year": s.publication_year,
                "venue": s.venue,
                "language": s.language,
                "source_type": s.source_type,
                "url": s.url,
                "abstract": s.abstract,
                "is_verified": s.is_verified,
                "verification_source": s.verification_source,
                "peer_review_status": s.peer_review_status,
                "csl_json": s.csl_json or {},
                "user_notes": s.user_notes,
                "created_at": s.created_at.isoformat(),
            }
            for s in sources
        ],
        "chat_messages": [
            {
                "role": m.role,
                "content": m.content,
                "model_used": m.model_used,
                "prompt_tokens": m.prompt_tokens,
                "completion_tokens": m.completion_tokens,
                "estimated_cost_usd": m.estimated_cost_usd,
                "created_at": m.created_at.isoformat(),
            }
            for m in chat_messages
        ],
        "writing_drafts": draft_payloads,
        "verification_reports": [
            {
                "draft_id": vr.draft_id,
                "scope_summary": vr.scope_summary,
                "summary_json": vr.summary_json or {},
                "similarity_matches_json": vr.similarity_matches_json or [],
                "issues_json": vr.issues_json or [],
                "model_used": vr.model_used,
                "prompt_tokens": vr.prompt_tokens,
                "completion_tokens": vr.completion_tokens,
                "estimated_cost_usd": vr.estimated_cost_usd,
                "created_at": vr.created_at.isoformat(),
            }
            for vr in reports
        ],
        "presentations": pres_payloads,
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project_bundle.json", json.dumps(bundle, ensure_ascii=False, indent=2))
        proj_upload_dir = settings.uploads_dir / project.id
        if proj_upload_dir.exists():
            for doc in documents:
                file_path = proj_upload_dir / doc.stored_filename
                if file_path.is_file():
                    zf.write(file_path, arcname=f"files/{doc.stored_filename}")

    slug = _slugify_filename(project.title)
    return buf.getvalue(), f"{slug}.ilearner.zip"


def import_project_bundle_zip(db: Session, zip_bytes: bytes) -> Project:
    """Import a portable .ilearner.zip bundle into a fresh local project with newly generated UUIDs."""
    settings = get_settings()
    if len(zip_bytes) > MAX_ARCHIVE_BYTES:
        raise AppError("Project bundle archive exceeds maximum size.", code="file_too_large", status_code=413)

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as archive:
            for member in archive.infolist():
                _validate_archive_member(member.filename)

            if "project_bundle.json" not in archive.namelist():
                raise AppError(
                    "Archive is missing project_bundle.json.",
                    code="invalid_project_bundle",
                    status_code=400,
                )

            bundle = json.loads(archive.read("project_bundle.json").decode("utf-8"))
            if (bundle.get("manifest") or {}).get("format") != BACKUP_FORMAT_PROJECT:
                raise AppError(
                    "Unsupported project bundle format.",
                    code="invalid_project_bundle",
                    status_code=400,
                )

            proj_data = bundle.get("project") or {}
            now = datetime.now(timezone.utc)
            new_project_id = str(uuid.uuid4())

            # Optional University Profile (imported cleanly as a standalone copy first, source_document_id wired later)
            profile_data = bundle.get("university_profile")
            new_profile: UniversityProfile | None = None
            if isinstance(profile_data, dict):
                new_profile = UniversityProfile(
                    id=str(uuid.uuid4()),
                    name=str(profile_data.get("name") or "Imported University Profile")[:255],
                    institution=profile_data.get("institution"),
                    academic_mode=str(profile_data.get("academic_mode") or "general"),
                    source_document_id=None,
                    rules_json=dict(profile_data.get("rules_json") or {}),
                    confidence_map_json=dict(profile_data.get("confidence_map_json") or {}),
                    is_reusable_template=bool(profile_data.get("is_reusable_template", True)),
                    created_at=now,
                    updated_at=now,
                )
                db.add(new_profile)
                db.flush()

            project = Project(
                id=new_project_id,
                title=str(proj_data.get("title") or "Imported Project")[:255],
                description=proj_data.get("description"),
                academic_mode=str(proj_data.get("academic_mode") or "coursework"),
                language=str(proj_data.get("language") or "uk"),
                university_profile_id=new_profile.id if new_profile else None,
                created_at=now,
                updated_at=now,
            )
            db.add(project)
            db.flush()

            # Documents + binary files
            doc_id_map: dict[str, str] = {}
            files_to_write: list[tuple[Path, bytes]] = []
            proj_upload_dir = settings.uploads_dir / new_project_id
            for doc_row in bundle.get("documents") or []:
                old_doc_id = str(doc_row.get("id") or "")
                new_doc_id = str(uuid.uuid4())
                if old_doc_id:
                    doc_id_map[old_doc_id] = new_doc_id
                file_type = str(doc_row.get("file_type") or "txt")
                old_stored = str(doc_row.get("stored_filename") or "")
                new_stored = f"{uuid.uuid4()}.{file_type}"
                bundle_member = f"files/{old_stored}"
                if old_stored and bundle_member in archive.namelist():
                    files_to_write.append((proj_upload_dir / new_stored, archive.read(bundle_member)))
                db.add(
                    ProjectDocument(
                        id=new_doc_id,
                        project_id=new_project_id,
                        original_filename=str(doc_row.get("original_filename") or f"document.{file_type}")[:255],
                        stored_filename=new_stored,
                        file_type=file_type,
                        file_size_bytes=int(doc_row.get("file_size_bytes") or 0),
                        extracted_text=doc_row.get("extracted_text"),
                        uploaded_at=_parse_iso_dt(doc_row.get("uploaded_at")),
                    )
                )

            if new_profile and profile_data and profile_data.get("source_document_id"):
                mapped_doc_id = doc_id_map.get(str(profile_data["source_document_id"]))
                if mapped_doc_id:
                    new_profile.source_document_id = mapped_doc_id

            # Sources (preserve old -> new ID map so every [@source_id] & slide mapping resolves accurately)
            source_id_map: dict[str, str] = {}
            for src_row in bundle.get("sources") or []:
                old_sid = str(src_row.get("id") or "")
                new_sid = str(uuid.uuid4())
                if old_sid:
                    source_id_map[old_sid] = new_sid
                db.add(
                    ProjectSource(
                        id=new_sid,
                        project_id=new_project_id,
                        doi=src_row.get("doi"),
                        openalex_id=src_row.get("openalex_id"),
                        title=str(src_row.get("title") or "Untitled Source"),
                        authors_json=list(src_row.get("authors_json") or []),
                        publication_year=src_row.get("publication_year"),
                        venue=src_row.get("venue"),
                        language=src_row.get("language"),
                        source_type=str(src_row.get("source_type") or "journal-article"),
                        url=src_row.get("url"),
                        abstract=src_row.get("abstract"),
                        is_verified=bool(src_row.get("is_verified", False)),
                        verification_source=src_row.get("verification_source"),
                        peer_review_status=str(src_row.get("peer_review_status") or "unverified"),
                        csl_json=dict(src_row.get("csl_json") or {}),
                        user_notes=src_row.get("user_notes"),
                        created_at=_parse_iso_dt(src_row.get("created_at")),
                    )
                )

            # Chat history
            for msg_row in bundle.get("chat_messages") or []:
                db.add(
                    ChatMessage(
                        id=str(uuid.uuid4()),
                        project_id=new_project_id,
                        role=str(msg_row.get("role") or "user"),
                        content=str(msg_row.get("content") or ""),
                        model_used=msg_row.get("model_used"),
                        prompt_tokens=int(msg_row.get("prompt_tokens") or 0),
                        completion_tokens=int(msg_row.get("completion_tokens") or 0),
                        estimated_cost_usd=float(msg_row.get("estimated_cost_usd") or 0.0),
                        created_at=_parse_iso_dt(msg_row.get("created_at")),
                    )
                )

            # Writing drafts, sections, versions & agent runs
            draft_id_map: dict[str, str] = {}
            section_id_map: dict[str, str] = {}
            for draft_row in bundle.get("writing_drafts") or []:
                old_draft_id = str(draft_row.get("id") or "")
                new_draft_id = str(uuid.uuid4())
                if old_draft_id:
                    draft_id_map[old_draft_id] = new_draft_id
                db.add(
                    WritingDraft(
                        id=new_draft_id,
                        project_id=new_project_id,
                        title=str(draft_row.get("title") or "Imported Draft")[:255],
                        writing_mode=str(draft_row.get("writing_mode") or "coursework"),
                        citation_style=str(draft_row.get("citation_style") or "dstu-8302-2015"),
                        outline_json=dict(draft_row.get("outline_json") or {}),
                        status=str(draft_row.get("status") or "outline"),
                        max_revision_cycles=int(draft_row.get("max_revision_cycles") or 2),
                        created_at=_parse_iso_dt(draft_row.get("created_at")),
                        updated_at=_parse_iso_dt(draft_row.get("updated_at")),
                    )
                )
                db.flush()

                for sec_row in draft_row.get("sections") or []:
                    old_sec_id = str(sec_row.get("id") or "")
                    new_sec_id = str(uuid.uuid4())
                    if old_sec_id:
                        section_id_map[old_sec_id] = new_sec_id
                    mapped_sids = [
                        source_id_map.get(sid, sid)
                        for sid in (sec_row.get("mapped_source_ids_json") or [])
                        if source_id_map.get(sid, sid) in set(source_id_map.values())
                    ]
                    db.add(
                        DraftSection(
                            id=new_sec_id,
                            draft_id=new_draft_id,
                            section_order=int(sec_row.get("section_order") or 1),
                            heading=str(sec_row.get("heading") or "Section")[:255],
                            level=int(sec_row.get("level") or 1),
                            instructions=sec_row.get("instructions"),
                            target_words=sec_row.get("target_words"),
                            mapped_source_ids_json=mapped_sids,
                            content_markdown=_remap_citations_in_text(
                                str(sec_row.get("content_markdown") or ""), source_id_map
                            ),
                            word_count=int(sec_row.get("word_count") or 0),
                            current_cycle=int(sec_row.get("current_cycle") or 0),
                            status=str(sec_row.get("status") or "pending"),
                            updated_at=_parse_iso_dt(sec_row.get("updated_at")),
                        )
                    )
                    db.flush()

                    for ver_row in sec_row.get("versions") or []:
                        db.add(
                            SectionVersion(
                                id=str(uuid.uuid4()),
                                section_id=new_sec_id,
                                version_number=int(ver_row.get("version_number") or 1),
                                content_markdown=_remap_citations_in_text(
                                    str(ver_row.get("content_markdown") or ""), source_id_map
                                ),
                                change_summary=ver_row.get("change_summary"),
                                created_by=str(ver_row.get("created_by") or "user"),
                                created_at=_parse_iso_dt(ver_row.get("created_at")),
                            )
                        )

                for run_row in draft_row.get("agent_runs") or []:
                    old_sec = run_row.get("section_id")
                    db.add(
                        AgentRun(
                            id=str(uuid.uuid4()),
                            draft_id=new_draft_id,
                            section_id=section_id_map.get(str(old_sec)) if old_sec else None,
                            agent_role=str(run_row.get("agent_role") or "writing"),
                            cycle_number=int(run_row.get("cycle_number") or 0),
                            model_used=run_row.get("model_used"),
                            structured_output_json=run_row.get("structured_output_json"),
                            prompt_tokens=int(run_row.get("prompt_tokens") or 0),
                            completion_tokens=int(run_row.get("completion_tokens") or 0),
                            estimated_cost_usd=float(run_row.get("estimated_cost_usd") or 0.0),
                            created_at=_parse_iso_dt(run_row.get("created_at")),
                        )
                    )

            # Verification reports
            for vr_row in bundle.get("verification_reports") or []:
                mapped_draft = draft_id_map.get(str(vr_row.get("draft_id") or ""))
                if not mapped_draft:
                    continue
                remapped_issues = []
                for issue in vr_row.get("issues_json") or []:
                    if isinstance(issue, dict):
                        copy_issue = dict(issue)
                        if copy_issue.get("section_id") and str(copy_issue["section_id"]) in section_id_map:
                            copy_issue["section_id"] = section_id_map[str(copy_issue["section_id"])]
                        remapped_issues.append(copy_issue)
                remapped_matches = []
                for m in vr_row.get("similarity_matches_json") or []:
                    if isinstance(m, dict):
                        copy_match = dict(m)
                        if copy_match.get("section_id") and str(copy_match["section_id"]) in section_id_map:
                            copy_match["section_id"] = section_id_map[str(copy_match["section_id"])]
                        remapped_matches.append(copy_match)

                db.add(
                    VerificationReport(
                        id=str(uuid.uuid4()),
                        project_id=new_project_id,
                        draft_id=mapped_draft,
                        scope_summary=str(vr_row.get("scope_summary") or "Imported audit")[:255],
                        summary_json=dict(vr_row.get("summary_json") or {}),
                        similarity_matches_json=remapped_matches,
                        issues_json=remapped_issues,
                        model_used=vr_row.get("model_used"),
                        prompt_tokens=int(vr_row.get("prompt_tokens") or 0),
                        completion_tokens=int(vr_row.get("completion_tokens") or 0),
                        estimated_cost_usd=float(vr_row.get("estimated_cost_usd") or 0.0),
                        created_at=_parse_iso_dt(vr_row.get("created_at")),
                    )
                )

            # Presentations & slides
            valid_new_source_ids = set(source_id_map.values())
            for pres_row in bundle.get("presentations") or []:
                old_pres_draft = pres_row.get("draft_id")
                new_pres_id = str(uuid.uuid4())
                db.add(
                    Presentation(
                        id=new_pres_id,
                        project_id=new_project_id,
                        draft_id=draft_id_map.get(str(old_pres_draft)) if old_pres_draft else None,
                        title=str(pres_row.get("title") or "Imported Presentation")[:255],
                        presentation_type=str(pres_row.get("presentation_type") or "coursework_defense"),
                        language=str(pres_row.get("language") or "uk"),
                        theme=str(pres_row.get("theme") or "classic_navy"),
                        content_density=str(pres_row.get("content_density") or "concise"),
                        target_slide_count=int(pres_row.get("target_slide_count") or 10),
                        include_speaker_notes=bool(pres_row.get("include_speaker_notes", True)),
                        include_citations=bool(pres_row.get("include_citations", True)),
                        status=str(pres_row.get("status") or "draft"),
                        created_at=_parse_iso_dt(pres_row.get("created_at")),
                        updated_at=_parse_iso_dt(pres_row.get("updated_at")),
                    )
                )
                db.flush()

                for sl_row in pres_row.get("slides") or []:
                    mapped_slide_sids = [
                        source_id_map.get(sid, sid)
                        for sid in (sl_row.get("mapped_source_ids_json") or [])
                        if source_id_map.get(sid, sid) in valid_new_source_ids
                    ]
                    db.add(
                        PresentationSlide(
                            id=str(uuid.uuid4()),
                            presentation_id=new_pres_id,
                            slide_order=int(sl_row.get("slide_order") or 1),
                            layout_type=str(sl_row.get("layout_type") or "bullets"),
                            title=str(sl_row.get("title") or "Slide")[:255],
                            content_json=_remap_citations_in_json(
                                dict(sl_row.get("content_json") or {}), source_id_map
                            ),
                            speaker_notes=_remap_citations_in_text(
                                str(sl_row.get("speaker_notes") or ""), source_id_map
                            ),
                            mapped_source_ids_json=mapped_slide_sids,
                            warnings_json=list(sl_row.get("warnings_json") or []),
                            updated_at=_parse_iso_dt(sl_row.get("updated_at")),
                        )
                    )

            db.commit()
            db.refresh(project)

            if files_to_write:
                proj_upload_dir.mkdir(parents=True, exist_ok=True)
                for dest_path, raw_bytes in files_to_write:
                    dest_path.write_bytes(raw_bytes)

            return project
    except AppError:
        raise
    except (zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise AppError(
            "Invalid or corrupted .ilearner.zip bundle.",
            code="invalid_project_bundle",
            status_code=400,
        ) from exc
