from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.services.antigravity_service import (
    AGENT_NAME,
    STRIPPED_ENV_VARS,
    AntigravityACPClient,
    classify_antigravity_error,
    ensure_agy_runtime_dir,
    parse_models_output,
    parse_usage_output,
    sanitized_agy_env,
    strip_think_blocks,
)


class _FakeWriter:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.sent: list[dict[str, Any]] = []
        self._closed = False

    def write(self, data: bytes) -> None:
        for line in data.decode("utf-8").splitlines():
            if line.strip():
                msg = json.loads(line)
                self.sent.append(msg)
                self._handler(msg)

    async def drain(self) -> None:
        return None

    def is_closing(self) -> bool:
        return self._closed

    def close(self) -> None:
        self._closed = True


class _FakeReader:
    def __init__(self, queue: asyncio.Queue[bytes]) -> None:
        self._queue = queue

    async def readline(self) -> bytes:
        return await self._queue.get()

    async def read(self, _n: int = -1) -> bytes:
        return b""


class _FakeProc:
    def __init__(self, scripted_mode: str = "normal") -> None:
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
        self.mode = scripted_mode
        self.stdin = _FakeWriter(self._on_client_msg)
        self.stdout = _FakeReader(self._queue)
        self.stderr = _FakeReader(asyncio.Queue())
        self.returncode: int | None = None
        self.terminated = False

    def _push(self, payload: dict[str, Any]) -> None:
        self._queue.put_nowait((json.dumps(payload) + "\n").encode("utf-8"))

    def _on_client_msg(self, msg: dict[str, Any]) -> None:
        method = msg.get("method")
        req_id = msg.get("id")
        if method == "initialize":
            self._push({"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": 1}})
        elif method == "session/new":
            self._push({"jsonrpc": "2.0", "id": req_id, "result": {"sessionId": "sid-test-1"}})
        elif method == "session/set_model":
            self._push({"jsonrpc": "2.0", "id": req_id, "result": {}})
        elif method == "session/close":
            self._push({"jsonrpc": "2.0", "id": req_id, "result": {}})
        elif method == "session/prompt":
            if self.mode == "permission_request":
                self._push(
                    {
                        "jsonrpc": "2.0",
                        "id": 999,
                        "method": "session/request_permission",
                        "params": {"tool": "shell"},
                    }
                )
            elif self.mode == "tool_call":
                self._push(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/update",
                        "params": {
                            "update": {"sessionUpdate": "tool_call", "title": "run_command"}
                        },
                    }
                )
            else:
                self._push(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/update",
                        "params": {
                            "update": {
                                "sessionUpdate": "agent_message_chunk",
                                "content": {"type": "text", "text": "<think>internal plan"},
                            }
                        },
                    }
                )
                self._push(
                    {
                        "jsonrpc": "2.0",
                        "method": "session/update",
                        "params": {
                            "update": {
                                "sessionUpdate": "agent_message_chunk",
                                "content": {"type": "text", "text": "</think>Academic answer."},
                            }
                        },
                    }
                )
                self._push({"jsonrpc": "2.0", "id": req_id, "result": {"stopReason": "end_turn"}})

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = 0

    def kill(self) -> None:
        self.terminated = True
        self.returncode = -9

    async def wait(self) -> int:
        return int(self.returncode or 0)


def test_sanitized_env_strips_all_api_keys(monkeypatch) -> None:
    for var in STRIPPED_ENV_VARS:
        monkeypatch.setenv(var, "secret-should-be-stripped")
    monkeypatch.setenv("ILEARNER_KEEP_ME", "ok")

    env = sanitized_agy_env()
    for var in STRIPPED_ENV_VARS:
        assert var not in env
    assert env["ILEARNER_KEEP_ME"] == "ok"


def test_runtime_dir_creates_strict_no_tools_agent(tmp_path: Path) -> None:
    runtime_dir = ensure_agy_runtime_dir(tmp_path)
    assert (runtime_dir / ".git").is_dir()
    agent_md = runtime_dir / ".agents" / "agents" / f"{AGENT_NAME}.md"
    assert agent_md.is_file()
    content = agent_md.read_text(encoding="utf-8")
    assert "tools: []" in content
    assert "excludeDefaultComponents: true" in content
    strict = json.loads((runtime_dir / "settings.strict.json").read_text(encoding="utf-8"))
    assert strict == {"toolPermission": "strict", "permissions": {"deny": ["*"]}}


def test_error_classification_and_think_stripping() -> None:
    assert strip_think_blocks("<think>secret thoughts</think>\nFinal text") == "Final text"
    assert classify_antigravity_error("agy_not_installed")[0] == "agy_not_installed"
    assert classify_antigravity_error("User is unauthenticated, please run agy login")[0] == "auth_error"
    assert classify_antigravity_error("429 quota exceeded / resource exhausted")[0] == "rate_limit"
    assert classify_antigravity_error("Unknown model foo-bar")[0] == "bad_request"
    assert classify_antigravity_error("Request timed out")[0] == "timeout"
    assert classify_antigravity_error("Disallowed tool call: tool_call")[0] == "tool_blocked"


def test_parse_models_and_usage_output() -> None:
    models = parse_models_output(
        "gemini-4-hydrogen-low\tGemini 4 Hydrogen (Low)\n"
        "gemini-4-carbon-medium\tGemini 4 Carbon (Medium)\n"
    )
    assert models == [
        ("gemini-4-hydrogen-low", "Gemini 4 Hydrogen (Low)", True),
        ("gemini-4-carbon-medium", "Gemini 4 Carbon (Medium)", True),
    ]

    usage = parse_usage_output(
        "Gemini Models | Weekly Limit Remaining | 62%\n"
        "Claude and GPT models | Five Hour Limit Remaining | 100%\n"
    )
    assert len(usage) == 2
    assert usage[0]["group"] == "Gemini Models"
    assert usage[0]["remaining_percent"] == 62
    assert usage[1]["remaining_percent"] == 100


def test_acp_client_streaming_and_tool_blocking(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.antigravity_service.find_agy_executable",
        lambda: "C:/fake/agy.exe",
    )

    async def _run_normal() -> str:
        fake_proc = _FakeProc("normal")

        async def _spawn(*_args, **_kwargs):
            return fake_proc

        monkeypatch.setattr("asyncio.create_subprocess_exec", _spawn)
        client = AntigravityACPClient()
        chunks: list[str] = []
        async for delta in client.stream_prompt("Hello", "gemini-4-hydrogen-low"):
            chunks.append(delta)
        await client.shutdown()
        assert [m.get("method") for m in fake_proc.stdin.sent if "method" in m] == [
            "initialize",
            "session/new",
            "session/set_model",
            "session/prompt",
        ]
        return "".join(chunks)

    assert asyncio.run(_run_normal()) == "Academic answer."

    async def _run_permission_block() -> None:
        fake_proc = _FakeProc("permission_request")

        async def _spawn(*_args, **_kwargs):
            return fake_proc

        monkeypatch.setattr("asyncio.create_subprocess_exec", _spawn)
        client = AntigravityACPClient()
        with pytest.raises(RuntimeError, match="Tool permission blocked"):
            async for _ in client.stream_prompt("Do shell", "gemini-4-hydrogen-low"):
                pass
        rejection = next(m for m in fake_proc.stdin.sent if m.get("id") == 999)
        assert rejection["error"]["code"] == -32000

    asyncio.run(_run_permission_block())

    async def _run_tool_call_block() -> None:
        fake_proc = _FakeProc("tool_call")

        async def _spawn(*_args, **_kwargs):
            return fake_proc

        monkeypatch.setattr("asyncio.create_subprocess_exec", _spawn)
        client = AntigravityACPClient()
        with pytest.raises(RuntimeError, match="Disallowed tool call"):
            async for _ in client.stream_prompt("Call tool", "gemini-4-hydrogen-low"):
                pass
        assert any(m.get("method") == "session/cancel" for m in fake_proc.stdin.sent)

    asyncio.run(_run_tool_call_block())


def test_antigravity_api_endpoints_and_agent_configs(
    test_env: tuple[TestClient, sessionmaker[Session], Path],
    monkeypatch,
) -> None:
    client, _session_factory, _storage_dir = test_env

    # Providers endpoint exposes only zero-key Antigravity Cloud
    list_resp = client.get("/api/v1/providers")
    assert list_resp.status_code == 200
    providers = list_resp.json()
    assert len(providers) == 1
    assert providers[0]["provider_name"] == "antigravity"
    assert providers[0]["requires_api_key"] is False
    assert providers[0]["is_configured"] is True

    # Auto-connect key endpoint has been removed
    assert client.post("/api/v1/providers/auto-connect", json={"api_key": "AIzaSyGone"}).status_code in (404, 405)

    # Status & models endpoints
    async def fake_status():
        return {
            "installed": True,
            "executable_path": "C:/agy/agy.exe",
            "version": "1.6.0",
            "signed_in": True,
            "default_model": "gemini-4-hydrogen-low",
            "quota": [
                {
                    "group": "Gemini Models",
                    "window": "Weekly Limit Remaining",
                    "remaining_percent": 75,
                    "reset_info": None,
                    "raw_line": "Gemini Models | Weekly Limit Remaining | 75%",
                }
            ],
            "message": "Connected",
        }

    async def fake_models():
        return [
            ("gemini-4-hydrogen-low", "Gemini 4 Hydrogen (Low)", True),
            ("gemini-4-carbon-medium", "Gemini 4 Carbon (Medium)", True),
        ]

    monkeypatch.setattr("app.api.providers.get_antigravity_status", fake_status)
    monkeypatch.setattr("app.services.ai_service.fetch_live_models", fake_models)

    status_resp = client.get("/api/v1/antigravity/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["signed_in"] is True
    assert status_resp.json()["quota"][0]["remaining_percent"] == 75

    models_resp = client.get("/api/v1/antigravity/models")
    assert models_resp.status_code == 200
    assert any(m["id"] == "gemini-4-carbon-medium" for m in models_resp.json())

    # Ping test endpoint
    async def fake_stream_prompt(_prompt: str, _model_id: str, timeout_s: float = 180.0):
        del timeout_s
        yield "OK"

    monkeypatch.setattr("app.services.antigravity_service._ACP_CLIENT.stream_prompt", fake_stream_prompt)
    ping_ok = client.post("/api/v1/antigravity/test")
    assert ping_ok.status_code == 200
    assert ping_ok.json()["ok"] is True
    assert ping_ok.json()["provider_name"] == "antigravity"

    # Update general role config and verify fallback to general for other roles
    update_cfg = client.put(
        "/api/v1/agent-configs",
        json={
            "configs": [
                {
                    "agent_role": "general",
                    "provider_name": "antigravity",
                    "model_name": "gemini-4-carbon-high",
                    "temperature": 0.4,
                }
            ]
        },
    )
    assert update_cfg.status_code == 200
    by_role = {c["agent_role"]: c for c in update_cfg.json()}
    assert by_role["general"]["model_name"] == "gemini-4-carbon-high"
    assert by_role["general"]["is_inherited"] is False
    assert by_role["research"]["is_inherited"] is True
    assert by_role["research"]["effective_model_name"] == "gemini-4-carbon-high"

    # Usage endpoint starts at 0
    usage = client.get("/api/v1/usage")
    assert usage.status_code == 200
    assert usage.json()["total_messages"] == 0
