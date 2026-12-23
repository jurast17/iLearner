import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker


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


def test_streaming_chat_with_document_context_and_usage(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    client, _session_factory, _storage_dir = test_env

    # Create project and upload context document
    project = client.post(
        "/api/v1/projects",
        json={"title": "AI Thesis", "academic_mode": "coursework", "language": "en"},
    ).json()
    pid = project["id"]

    client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("syllabus.txt", b"Key requirement: cite 15 peer-reviewed papers.", "text/plain")},
    )

    captured_prompts: list[str] = []

    async def fake_stream_prompt(prompt_text: str, _model_id: str, timeout_s: float = 180.0):
        del timeout_s
        captured_prompts.append(prompt_text)
        yield "You must cite "
        yield "15 peer-reviewed papers."

    monkeypatch.setattr("app.services.antigravity_service._ACP_CLIENT.stream_prompt", fake_stream_prompt)

    stream_resp = client.post(
        f"/api/v1/projects/{pid}/chat/stream",
        json={"content": "What is the key requirement?", "agent_role": "general", "include_documents": True},
    )
    assert stream_resp.status_code == 200
    events = _parse_sse(stream_resp.text)

    event_names = [name for name, _ in events]
    assert event_names == ["meta", "delta", "delta", "done"]

    meta_payload = events[0][1]
    assert meta_payload["provider_name"] == "antigravity"
    assert meta_payload["model_used"] == "gemini-4-hydrogen-low"
    assert meta_payload["included_documents"] == ["syllabus.txt"]
    assert meta_payload["is_external"] is True

    done_payload = events[-1][1]
    assert done_payload["prompt_tokens"] > 0
    assert done_payload["completion_tokens"] > 0
    assert done_payload["estimated_cost_usd"] == 0.0

    # Verify uploaded document content was included in prompt
    assert any("15 peer-reviewed papers" in p for p in captured_prompts)

    # Verify chat history persisted in SQLite
    history = client.get(f"/api/v1/projects/{pid}/chat")
    assert history.status_code == 200
    msgs = history.json()
    assert len(msgs) == 2
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"
    assert msgs[1]["content"] == "You must cite 15 peer-reviewed papers."
    assert msgs[1]["prompt_tokens"] > 0
    assert msgs[1]["completion_tokens"] > 0

    # Verify usage summary reflects saved tokens
    usage = client.get("/api/v1/usage").json()
    assert usage["total_messages"] == 1
    assert usage["total_prompt_tokens"] > 0
    assert usage["total_completion_tokens"] > 0


def test_streaming_chat_handles_provider_error_gracefully(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    client, _session_factory, _storage_dir = test_env
    project = client.post("/api/v1/projects", json={"title": "Error Stream"}).json()
    pid = project["id"]

    async def fake_rate_limit(_prompt: str, _model_id: str, timeout_s: float = 180.0):
        del timeout_s
        raise RuntimeError("429 Quota exceeded / resource exhausted")
        yield ""  # pragma: no cover

    monkeypatch.setattr("app.services.antigravity_service._ACP_CLIENT.stream_prompt", fake_rate_limit)

    resp = client.post(
        f"/api/v1/projects/{pid}/chat/stream",
        json={"content": "Hello"},
    )
    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    assert events[-1][0] == "error"
    assert events[-1][1]["code"] == "rate_limit"
