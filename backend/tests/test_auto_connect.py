from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.models.research_provider import ResearchProviderConfig


def test_research_provider_config_encryption_and_masking(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
) -> None:
    client, session_factory, _storage_dir = test_env
    oa_key = "oa_test_secret_key_9911"

    save_oa = client.post(
        "/api/v1/research-providers",
        json={"provider_name": "openalex", "api_key": oa_key, "is_active": True},
    )
    assert save_oa.status_code == 200
    assert oa_key not in save_oa.text
    assert save_oa.json()["masked_api_key"] == "...9911"
    assert save_oa.json()["is_configured"] is True

    save_cr = client.post(
        "/api/v1/research-providers",
        json={"provider_name": "crossref", "contact_email": "student@university.edu.ua", "is_active": True},
    )
    assert save_cr.status_code == 200
    assert save_cr.json()["contact_email"] == "student@university.edu.ua"

    with session_factory() as db:
        oa_row = db.query(ResearchProviderConfig).filter_by(provider_name="openalex").one()
        assert oa_row.encrypted_api_key != oa_key

    listed = client.get("/api/v1/research-providers")
    assert listed.status_code == 200
    assert oa_key not in listed.text
    by_name = {item["provider_name"]: item for item in listed.json()}
    assert by_name["openalex"]["requires_api_key"] is True
    assert by_name["crossref"]["requires_api_key"] is False
