import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT_DIR = BACKEND_DIR.parent


def _default_desktop_storage_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "iLearner"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "iLearner"
    return Path.home() / ".local" / "share" / "iLearner"


def _default_storage_dir() -> Path:
    if getattr(sys, "frozen", False):
        return _default_desktop_storage_dir()
    return Path("./storage")


def _default_database_url() -> str:
    if getattr(sys, "frozen", False):
        db_path = _default_desktop_storage_dir() / "ilearner.db"
        return f"sqlite:///{db_path.as_posix()}"
    return "sqlite:///./storage/ilearner.db"


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "iLearner API"
    app_version: str = "2.0.0"
    ilearner_secret_key: str = Field(
        default="dev-only-fallback-change-me-in-env",
        description="Fernet key or secret passphrase used to encrypt research API keys.",
    )
    database_url: str = Field(default_factory=_default_database_url)
    storage_dir: Path = Field(
        default_factory=_default_storage_dir,
        validation_alias=AliasChoices("ILEARNER_STORAGE_DIR", "STORAGE_DIR", "storage_dir"),
    )
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://tauri.localhost",
        "https://tauri.localhost",
        "tauri://localhost",
    ]
    max_upload_size_mb: int = 25

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                import json

                return [str(item).strip() for item in json.loads(stripped)]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @property
    def resolved_storage_dir(self) -> Path:
        if self.storage_dir.is_absolute():
            return self.storage_dir
        return (BACKEND_DIR / self.storage_dir).resolve()

    @property
    def uploads_dir(self) -> Path:
        return self.resolved_storage_dir / "uploads"

    @property
    def resolved_database_url(self) -> str:
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            raw_path = self.database_url[len(prefix) :]
            if raw_path == ":memory:" or raw_path.startswith("file:"):
                return self.database_url
            db_path = Path(raw_path)
            if not db_path.is_absolute():
                db_path = (BACKEND_DIR / db_path).resolve()
            return f"sqlite:///{db_path.as_posix()}"
        return self.database_url

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
