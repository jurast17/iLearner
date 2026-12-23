from collections.abc import Generator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.database import Base, create_db_engine, get_db
from app.main import create_app


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[tuple[TestClient, sessionmaker[Session], Path], None, None]:
    db_path = tmp_path / "test_ilearner.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    fernet_key = Fernet.generate_key().decode()

    test_settings = Settings(
        ilearner_secret_key=fernet_key,
        database_url=f"sqlite:///{db_path.as_posix()}",
        storage_dir=storage_dir,
        cors_origins=["http://localhost:3000"],
        max_upload_size_mb=25,
    )

    monkeypatch.setattr("app.config.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.crypto_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.file_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.docx_export_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.pptx_export_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.backup_service.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.api.health.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.main.get_settings", lambda: test_settings)

    engine = create_db_engine(test_settings.resolved_database_url)
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)

    monkeypatch.setattr("app.api.chat.SessionLocal", TestingSessionLocal)
    monkeypatch.setattr("app.api.writing.SessionLocal", TestingSessionLocal)

    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        yield client, TestingSessionLocal, storage_dir

    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture()
def client(test_env: tuple[TestClient, sessionmaker[Session], Path]) -> TestClient:
    return test_env[0]
