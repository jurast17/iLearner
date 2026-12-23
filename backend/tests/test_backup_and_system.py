import io
import json
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient


def _seed_rich_project(client: TestClient) -> dict[str, Any]:
    client.post(
        "/api/v1/providers",
        json={"provider_name": "antigravity", "is_active": True},
    )
    client.post(
        "/api/v1/research-providers",
        json={"provider_name": "openalex", "api_key": "oa-secret-key-888", "is_active": True},
    )

    proj = client.post(
        "/api/v1/projects",
        json={
            "title": "Курсова Aero Design & Localization",
            "description": "Portable test project",
            "academic_mode": "coursework",
            "language": "uk",
        },
    ).json()
    project_id = proj["id"]

    # Create attached university profile
    profile = client.post(
        "/api/v1/profiles",
        json={
            "name": "DDPU Profile v1",
            "institution": "DDPU",
            "academic_mode": "coursework",
            "rules": {"citation_style": "dstu-8302-2015"},
            "confidence_map": {},
            "is_reusable_template": True,
            "attach_to_project_id": project_id,
        },
    ).json()

    # Upload document
    doc = client.post(
        f"/api/v1/projects/{project_id}/documents",
        files={"file": ("notes.txt", b"University methodological notes content.", "text/plain")},
    ).json()

    # Add source
    src = client.post(
        f"/api/v1/projects/{project_id}/sources",
        json={
            "title": "Human-Computer Interaction Patterns",
            "authors": [{"family": "Norman", "given": "D."}],
            "publication_year": 2023,
            "language": "en",
            "is_verified": True,
            "verification_source": "crossref",
        },
    ).json()

    # Create writing draft + outline + written text referencing source
    draft = client.post(
        f"/api/v1/projects/{project_id}/drafts",
        json={"title": "Main Paper", "writing_mode": "coursework", "citation_style": "dstu-8302-2015"},
    ).json()
    outline = client.put(
        f"/api/v1/drafts/{draft['id']}/outline",
        json={
            "sections": [
                {
                    "heading": "Introduction",
                    "level": 1,
                    "instructions": "Introduce topic",
                    "target_words": 200,
                    "mapped_source_ids": [src["id"]],
                }
            ]
        },
    ).json()
    sec_id = outline["sections"][0]["id"]
    client.patch(
        f"/api/v1/sections/{sec_id}",
        json={"content_markdown": f"Tactile interfaces improve clarity [@{src['id']}]."},
    )

    return {
        "project_id": project_id,
        "profile_id": profile["id"],
        "document_id": doc["id"],
        "source_id": src["id"],
        "draft_id": draft["id"],
    }


def test_system_diagnostics_and_full_backup_restore_roundtrip(test_env: Any) -> None:
    client, _session_maker, storage_dir = test_env
    seeded = _seed_rich_project(client)

    diag = client.get("/api/v1/system/diagnostics")
    assert diag.status_code == 200
    d = diag.json()
    assert d["app_version"] == "2.0.0"
    assert d["counts"]["projects"] == 1
    assert d["counts"]["documents"] == 1
    assert d["counts"]["sources"] == 1
    assert d["counts"]["writing_drafts"] == 1
    assert "antigravity" in d["configured_ai_providers"]
    assert "openalex" in d["configured_research_providers"]
    # Secrets never appear in diagnostics
    assert "AIzaSyBackupSecretKey999" not in diag.text
    assert "oa-secret-key-888" not in diag.text

    # Download shareable backup (default strips encrypted_api_key)
    backup_resp = client.post("/api/v1/system/backup")
    assert backup_resp.status_code == 200
    assert backup_resp.headers["content-type"] == "application/zip"
    backup_bytes = backup_resp.content

    with zipfile.ZipFile(io.BytesIO(backup_bytes), "r") as zf:
        names = zf.namelist()
        assert "ilearner.db" in names
        assert "manifest.json" in names
        assert any(n.startswith(f"uploads/{seeded['project_id']}/") for n in names)

        # Verify encrypted_api_key columns were scrubbed to NULL inside the backup DB
        db_extract = storage_dir / "inspected_backup.db"
        db_extract.write_bytes(zf.read("ilearner.db"))
        conn = sqlite3.connect(str(db_extract))
        ai_keys = conn.execute("SELECT encrypted_api_key FROM ai_providers").fetchall()
        res_keys = conn.execute("SELECT encrypted_api_key FROM research_provider_configs").fetchall()
        conn.close()
        assert all(row[0] is None for row in ai_keys)
        assert all(row[0] is None for row in res_keys)

    # Delete project, verify wiped, then restore from backup ZIP
    assert client.delete(f"/api/v1/projects/{seeded['project_id']}").status_code == 204
    assert client.get("/api/v1/projects").json() == []

    restore_resp = client.post(
        "/api/v1/system/restore",
        files={"file": ("backup.zip", backup_bytes, "application/zip")},
    )
    assert restore_resp.status_code == 200
    restored_info = restore_resp.json()
    assert restored_info["ok"] is True
    assert restored_info["restored_files_count"] == 1
    assert (storage_dir / "backups" / restored_info["safety_snapshot_filename"]).is_file()

    # Restored project & uploaded file are back cleanly
    projects_after = client.get("/api/v1/projects").json()
    assert len(projects_after) == 1
    assert projects_after[0]["id"] == seeded["project_id"]
    docs_after = client.get(f"/api/v1/projects/{seeded['project_id']}/documents").json()
    assert len(docs_after) == 1
    assert any((storage_dir / "uploads" / seeded["project_id"]).glob("*.txt"))


def test_project_bundle_export_and_import_remaps_ids_and_strips_keys(test_env: Any) -> None:
    client, _session_maker, storage_dir = test_env
    seeded = _seed_rich_project(client)

    exp = client.post(f"/api/v1/projects/{seeded['project_id']}/export-bundle")
    assert exp.status_code == 200
    bundle_bytes = exp.content

    with zipfile.ZipFile(io.BytesIO(bundle_bytes), "r") as zf:
        raw_json = zf.read("project_bundle.json").decode("utf-8")
        assert "AIzaSyBackupSecretKey999" not in raw_json
        assert "oa-secret-key-888" not in raw_json
        assert "encrypted_api_key" not in raw_json
        manifest = json.loads(raw_json)["manifest"]
        assert manifest["format"] == "ilearner-project-bundle"
        assert manifest["keys_included"] is False

    imp = client.post(
        "/api/v1/projects/import-bundle",
        files={"file": ("coursework.ilearner.zip", bundle_bytes, "application/zip")},
    )
    assert imp.status_code == 201
    imported = imp.json()
    new_pid = imported["id"]
    assert new_pid != seeded["project_id"]
    assert imported["title"] == "Курсова Aero Design & Localization"
    assert imported["document_count"] == 1
    assert imported["source_count"] == 1
    assert imported["university_profile_id"] is not None
    assert imported["university_profile_id"] != seeded["profile_id"]

    # Check source UUID & citation token remapped inside imported draft section
    new_sources = client.get(f"/api/v1/projects/{new_pid}/sources").json()
    new_sid = new_sources[0]["id"]
    assert new_sid != seeded["source_id"]

    new_drafts = client.get(f"/api/v1/projects/{new_pid}/drafts").json()
    detail = client.get(f"/api/v1/drafts/{new_drafts[0]['id']}").json()
    sec = detail["sections"][0]
    assert sec["mapped_source_ids"] == [new_sid]
    assert f"[@{new_sid}]" in sec["content_markdown"]
    assert seeded["source_id"] not in sec["content_markdown"]

    # Check uploaded file copied to new project directory
    new_docs = client.get(f"/api/v1/projects/{new_pid}/documents").json()
    assert len(new_docs) == 1
    assert any((Path(storage_dir) / "uploads" / new_pid).glob("*.txt"))


def test_backup_restore_rejects_corrupted_and_traversal_zips(client: TestClient) -> None:
    bad_zip = client.post(
        "/api/v1/system/restore",
        files={"file": ("broken.zip", b"not-a-zip", "application/zip")},
    )
    assert bad_zip.status_code == 400
    assert bad_zip.json()["code"] == "invalid_backup_archive"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../evil.txt", "pwnd")
    traversal = client.post(
        "/api/v1/system/restore",
        files={"file": ("evil.zip", buf.getvalue(), "application/zip")},
    )
    assert traversal.status_code == 400
    assert traversal.json()["code"] == "invalid_backup_archive"
