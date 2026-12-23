from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.models.document import ProjectDocument


def test_project_crud_and_cascade_delete(test_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, session_factory, storage_dir = test_env

    # Create two projects
    first = client.post(
        "/api/v1/projects",
        json={
            "title": "Coursework on Distributed Systems",
            "description": "Raft and Paxos comparison",
            "academic_mode": "coursework",
            "language": "en",
        },
    )
    assert first.status_code == 201
    p1 = first.json()
    assert p1["title"] == "Coursework on Distributed Systems"
    assert p1["document_count"] == 0
    assert p1["message_count"] == 0

    second = client.post(
        "/api/v1/projects",
        json={
            "title": "Магістерська робота",
            "academic_mode": "scientific_paper",
            "language": "uk",
        },
    )
    assert second.status_code == 201
    p2 = second.json()

    # List projects ordered by updated_at desc (p2 most recent)
    listed = client.get("/api/v1/projects")
    assert listed.status_code == 200
    items = listed.json()
    assert [item["id"] for item in items] == [p2["id"], p1["id"]]

    # Update p1 -> bumps updated_at so p1 moves to top
    patched = client.patch(
        f"/api/v1/projects/{p1['id']}",
        json={"title": "Distributed Consensus Coursework", "academic_mode": "report"},
    )
    assert patched.status_code == 200
    assert patched.json()["title"] == "Distributed Consensus Coursework"
    assert patched.json()["academic_mode"] == "report"

    listed_after_patch = client.get("/api/v1/projects").json()
    assert [item["id"] for item in listed_after_patch] == [p1["id"], p2["id"]]

    # Upload a document to p1 to verify cascade delete removes DB row + disk file
    upload = client.post(
        f"/api/v1/projects/{p1['id']}/documents",
        files={"file": ("notes.txt", b"Consensus notes", "text/plain")},
    )
    assert upload.status_code == 201
    project_upload_dir = storage_dir / "uploads" / p1["id"]
    assert project_upload_dir.exists()
    assert len(list(project_upload_dir.iterdir())) == 1

    # Get project detail
    detail = client.get(f"/api/v1/projects/{p1['id']}")
    assert detail.status_code == 200
    assert detail.json()["document_count"] == 1
    assert detail.json()["recent_messages"] == []

    # Delete p1
    deleted = client.delete(f"/api/v1/projects/{p1['id']}")
    assert deleted.status_code == 204
    assert not project_upload_dir.exists()

    with session_factory() as db:
        remaining_docs = db.query(ProjectDocument).filter_by(project_id=p1["id"]).all()
        assert remaining_docs == []

    # 404 on missing project
    missing = client.get(f"/api/v1/projects/{p1['id']}")
    assert missing.status_code == 404
    assert missing.json()["code"] == "project_not_found"
