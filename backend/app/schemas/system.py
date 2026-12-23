from pydantic import BaseModel, Field


class StorageRecordCounts(BaseModel):
    projects: int = 0
    documents: int = 0
    sources: int = 0
    university_profiles: int = 0
    writing_drafts: int = 0
    draft_sections: int = 0
    verification_reports: int = 0
    presentations: int = 0
    presentation_slides: int = 0


class SystemDiagnosticsResponse(BaseModel):
    app_version: str
    database_size_bytes: int
    uploads_size_bytes: int
    exports_size_bytes: int
    total_storage_bytes: int
    counts: StorageRecordCounts
    configured_ai_providers: list[str] = Field(default_factory=list)
    configured_research_providers: list[str] = Field(default_factory=list)


class RestoreBackupResponse(BaseModel):
    ok: bool = True
    message: str
    safety_snapshot_filename: str
    restored_files_count: int = 0
    restored_db_size_bytes: int = 0
