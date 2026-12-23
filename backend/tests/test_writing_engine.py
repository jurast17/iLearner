import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.models.writing import AgentRun, DraftSection, SectionVersion, WritingDraft


def _parse_sse(raw_body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw_body.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: ") :].strip()
            elif line.startswith("data: "):
                data_line = line[len("data: ") :].strip()
        if data_line:
            events.append((event_name, json.loads(data_line)))
    return events


def _setup_project_with_source(client: TestClient) -> tuple[str, str]:
    project = client.post(
        "/api/v1/projects",
        json={"title": "M3 Writing Project", "academic_mode": "coursework", "language": "uk"},
    ).json()
    pid = project["id"]
    src = client.post(
        f"/api/v1/projects/{pid}/sources",
        json={
            "doi": "10.1000/test-src-1",
            "title": "Методи побудови академічних систем",
            "authors": [{"family": "Коваленко", "given": "Олена"}],
            "publication_year": 2024,
            "venue": "Вісник НАН України",
            "language": "uk",
            "is_verified": True,
            "verification_source": "openalex",
        },
    ).json()
    return pid, src["id"]


def test_outline_drafting_review_versioning_and_cascade(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    client, session_factory, _storage_dir = test_env
    pid, src_id = _setup_project_with_source(client)

    draft_resp = client.post(
        f"/api/v1/projects/{pid}/drafts",
        json={"title": "Coursework Draft", "writing_mode": "coursework", "citation_style": "dstu-8302-2015"},
    )
    assert draft_resp.status_code == 201
    draft_id = draft_resp.json()["id"]

    # 1. Mock outline generation (include a fake source ID to confirm sanitization drops it)
    async def fake_outline_completion(_prompt: str, _model_id: str, timeout_s: float = 180.0):
        del timeout_s
        outline_payload = {
            "sections": [
                {
                    "heading": "Вступ",
                    "level": 1,
                    "instructions": "Introduce problem and goal.",
                    "target_words": 300,
                    "mapped_source_ids": [src_id, "00000000-fake-id"],
                },
                {
                    "heading": "Розділ 1. Теоретичні засади",
                    "level": 1,
                    "instructions": "Analyze theory.",
                    "target_words": 600,
                    "mapped_source_ids": [src_id],
                },
            ]
        }
        yield json.dumps(outline_payload)

    monkeypatch.setattr("app.services.antigravity_service._ACP_CLIENT.stream_prompt", fake_outline_completion)

    outline_resp = client.post(f"/api/v1/drafts/{draft_id}/outline/generate")
    assert outline_resp.status_code == 200
    sections = outline_resp.json()["sections"]
    assert len(sections) == 2
    assert sections[0]["mapped_source_ids"] == [src_id]
    sec1_id = sections[0]["id"]

    # Update outline manually
    updated_outline = client.put(
        f"/api/v1/drafts/{draft_id}/outline",
        json={
            "sections": [
                {
                    "id": sec1_id,
                    "heading": "Вступ (оновлено)",
                    "level": 1,
                    "instructions": "Updated instructions",
                    "target_words": 350,
                    "mapped_source_ids": [src_id],
                }
            ]
        },
    )
    assert updated_outline.status_code == 200
    assert len(updated_outline.json()["sections"]) == 1

    # 2. Stream Performer draft with a hallucinated citation to confirm validator catches it
    async def fake_stream_draft(_prompt: str, _model_id: str, timeout_s: float = 180.0):
        del timeout_s
        yield f"Valid ref [@{src_id}, с. 5] "
        yield "and bad ref [@hallucinated-999]."

    monkeypatch.setattr("app.services.antigravity_service._ACP_CLIENT.stream_prompt", fake_stream_draft)
    stream_resp = client.post(f"/api/v1/sections/{sec1_id}/draft/stream")
    assert stream_resp.status_code == 200
    events = _parse_sse(stream_resp.text)
    cit_event = next(p for name, p in events if name == "citation_check")
    assert cit_event["is_valid"] is False
    assert cit_event["violations"][0]["source_id"] == "hallucinated-999"

    # 3. Concurrent Evaluator + Maverick review detects invalid token programmatically
    async def fake_review_calls(prompt_text: str, _model_id: str, timeout_s: float = 180.0):
        del timeout_s
        if "Evaluator" in prompt_text:
            payload = {
                "overall_assessment": "ready",
                "revision_required": False,
                "issues": [],
            }
        else:
            payload = {
                "suggestions": [
                    {
                        "id": "mav-1",
                        "angle_type": "counterargument",
                        "summary": "Consider computational cost.",
                        "rationale": "Balances theoretical overview.",
                        "requires_source_verification": True,
                    }
                ]
            }
        yield json.dumps(payload)

    monkeypatch.setattr("app.services.antigravity_service._ACP_CLIENT.stream_prompt", fake_review_calls)
    review_resp = client.post(f"/api/v1/sections/{sec1_id}/review")
    assert review_resp.status_code == 200
    review_data = review_resp.json()
    # Programmatic citation integrity check must override Evaluator's false 'ready'
    assert review_data["evaluator"]["revision_required"] is True
    assert review_data["evaluator"]["issues"][0]["category"] == "citation_integrity"
    assert review_data["maverick"]["suggestions"][0]["requires_source_verification"] is True
    assert review_data["section_status"] == "needs_revision"

    # 4. Manual edit + version history + rollback restore
    edit_resp = client.patch(
        f"/api/v1/sections/{sec1_id}",
        json={"content_markdown": f"Clean grounded text [@{src_id}].", "change_summary": "Removed bad ref"},
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["word_count"] == 4

    versions = client.get(f"/api/v1/sections/{sec1_id}/versions").json()
    assert len(versions) == 2
    v1_id = next(v["id"] for v in versions if v["version_number"] == 1)

    restored = client.post(f"/api/v1/sections/{sec1_id}/versions/{v1_id}/restore")
    assert restored.status_code == 200
    assert "hallucinated-999" in restored.json()["content_markdown"]

    # 5. Cascade delete draft cleans sections, versions, and agent runs
    del_resp = client.delete(f"/api/v1/drafts/{draft_id}")
    assert del_resp.status_code == 204
    with session_factory() as db:
        assert db.query(WritingDraft).filter_by(id=draft_id).all() == []
        assert db.query(DraftSection).filter_by(draft_id=draft_id).all() == []
        assert db.query(SectionVersion).filter_by(section_id=sec1_id).all() == []
        assert db.query(AgentRun).filter_by(draft_id=draft_id).all() == []


def test_bounded_pipeline_caps_at_max_two_cycles(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    client, _session_factory, _storage_dir = test_env
    pid, src_id = _setup_project_with_source(client)

    draft = client.post(
        f"/api/v1/projects/{pid}/drafts",
        json={"title": "Bounded Pipeline Draft", "writing_mode": "essay", "max_revision_cycles": 2},
    ).json()
    draft_id = draft["id"]
    outline = client.put(
        f"/api/v1/drafts/{draft_id}/outline",
        json={
            "sections": [
                {
                    "heading": "Introduction",
                    "level": 1,
                    "target_words": 200,
                    "mapped_source_ids": [src_id],
                }
            ]
        },
    ).json()
    sec_id = outline["sections"][0]["id"]

    async def fake_pipeline_llm(prompt_text: str, _model_id: str, timeout_s: float = 180.0):
        del timeout_s
        if "JSON Schema" in prompt_text:
            if "Evaluator" in prompt_text:
                payload = {
                    "overall_assessment": "needs_revision",
                    "revision_required": True,
                    "issues": [
                        {
                            "id": "iss-1",
                            "category": "tone",
                            "severity": "medium",
                            "location": "para 1",
                            "description": "Tighten prose.",
                            "suggested_action": "Make concise.",
                        }
                    ],
                }
            else:
                payload = {"suggestions": []}
            yield json.dumps(payload)
        else:
            yield f"Grounded claim [@{src_id}]."

    monkeypatch.setattr("app.services.antigravity_service._ACP_CLIENT.stream_prompt", fake_pipeline_llm)

    resp = client.post(f"/api/v1/sections/{sec_id}/run-pipeline/stream", json={"max_cycles": 2})
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    done_payload = next(p for name, p in events if name == "done")
    assert done_payload["cycles_completed"] == 2
    assert done_payload["max_revision_cycles"] == 2
    assert done_payload["prompt_tokens"] > 0

    versions = client.get(f"/api/v1/sections/{sec_id}/versions").json()
    # Cycle 0 draft + Cycle 1 revision + Cycle 2 revision = 3 versions (hard capped)
    assert len(versions) == 3
