from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    original_filename: str
    file_type: str
    file_size_bytes: int
    text_length: int = 0
    text_preview: str = ""
    uploaded_at: datetime


class DocumentDetail(DocumentRead):
    extracted_text: str | None = None
