from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from app.config import get_settings

logger = logging.getLogger("ilearner.antigravity")

AGENT_NAME = "ilearner-brain"
DEFAULT_ANTIGRAVITY_MODEL = "gemini-4-hydrogen-low"
DEFAULT_ACADEMIC_MODEL = "gemini-4-carbon-medium"

STRIPPED_ENV_VARS: tuple[str, ...] = (
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GOOGLE_GENAI_USE_VERTEXAI",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "VERTEX_PROJECT",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)

# Curated fallback list matching live `agy models` output.
DEFAULT_ANTIGRAVITY_MODELS: list[tuple[str, str, bool]] = [
    ("gemini-4-hydrogen-low", "Gemini 4 Hydrogen (Low — Fast)", True),
    ("gemini-4-hydrogen-medium", "Gemini 4 Hydrogen (Medium)", False),
    ("gemini-4-carbon-medium", "Gemini 4 Carbon (Medium — Academic)", True),
    ("gemini-4-carbon-high", "Gemini 4 Carbon (High)", False),
    ("gemini-4-neon-medium", "Gemini 4 Neon (Medium)", False),
    ("gemini-4-neon-high", "Gemini 4 Neon (High)", False),
    ("claude-sonnet-5-5-medium", "Claude Sonnet 5.5 (Medium)", False),
    ("claude-opus-5-5-medium", "Claude Opus 5.5 (Medium)", False),
]

_RECOMMENDED_MODEL_IDS = {"gemini-4-hydrogen-low", "gemini-4-carbon-medium"}
_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", flags=re.IGNORECASE)
_PERCENT_RE = re.compile(r"(\d{1,3})\s*%")


def _creationflags() -> int:
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def find_agy_executable() -> str | None:
    """Locate the Antigravity CLI (`agy`) cross-platform on Windows, macOS, and Linux."""
    on_path = shutil.which("agy")
    if on_path:
        return on_path

    candidates: list[Path] = []
    home = Path.home()
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            lad = Path(local_app_data)
            candidates.append(lad / "agy" / "bin" / "agy.exe")
            candidates.append(lad / "Microsoft" / "WinGet" / "Links" / "agy.exe")
        candidates.append(home / ".local" / "bin" / "agy.exe")
    else:
        candidates.extend(
            [
                home / ".local" / "bin" / "agy",
                Path("/opt/homebrew/bin/agy"),
                Path("/usr/local/bin/agy"),
            ]
        )

    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return None


def sanitized_agy_env() -> dict[str, str]:
    """Return a copy of the environment with all ambient LLM API-key variables stripped."""
    env = dict(os.environ)
    for var in STRIPPED_ENV_VARS:
        env.pop(var, None)
    return env


def ensure_agy_runtime_dir(storage_dir: Path | None = None) -> Path:
    """Prepare the isolated, no-tools runtime workspace for `agy acp`."""
    base = storage_dir or get_settings().resolved_storage_dir
    runtime_dir = (base / "agy_runtime").resolve()
    (runtime_dir / ".git").mkdir(parents=True, exist_ok=True)
    agent_dir = runtime_dir / ".agents" / "agents"
    agent_dir.mkdir(parents=True, exist_ok=True)

    agent_md = (
        "---\n"
        f"name: {AGENT_NAME}\n"
        "description: iLearner scoped academic assistant (text and JSON only, no tools)\n"
        "mainAgent: true\n"
        "subagent: false\n"
        "tools: []\n"
        "excludeDefaultComponents: true\n"
        "---\n\n"
        "You are iLearner's scoped academic intelligence engine.\n"
        "Respond strictly with plain academic text, Markdown, or JSON as requested in the prompt.\n"
        "Never attempt to invoke tools, shell commands, web browsing, or filesystem access.\n"
    )
    (agent_dir / f"{AGENT_NAME}.md").write_text(agent_md, encoding="utf-8")

    strict_settings = json.dumps(
        {"toolPermission": "strict", "permissions": {"deny": ["*"]}},
        indent=2,
    )
    (runtime_dir / "settings.strict.json").write_text(strict_settings, encoding="utf-8")
    return runtime_dir


def strip_think_blocks(text: str) -> str:
    """Remove any <think>...</think> reasoning blocks emitted by a model."""
    if not text:
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    return cleaned.strip()


class _ThinkTagFilter:
    """Stateful streaming filter that drops <think>...</think> blocks across chunk boundaries."""

    def __init__(self) -> None:
        self._buffer = ""
        self._in_think = False

    def push(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buffer += chunk
        output: list[str] = []

        while self._buffer:
            lower = self._buffer.lower()
            if self._in_think:
                end_idx = lower.find("</think>")
                if end_idx == -1:
                    # Keep tail that could be the prefix of </think>
                    keep = min(len(self._buffer), len("</think>") - 1)
                    self._buffer = self._buffer[-keep:] if keep > 0 else ""
                    break
                self._buffer = self._buffer[end_idx + len("</think>") :]
                self._in_think = False
            else:
                start_idx = lower.find("<think>")
                if start_idx == -1:
                    # Hold back potential partial "<think" prefix at end of chunk
                    partial = 0
                    tag = "<think>"
                    for i in range(1, len(tag)):
                        if lower.endswith(tag[:i]):
                            partial = i
                    if partial:
                        output.append(self._buffer[:-partial])
                        self._buffer = self._buffer[-partial:]
                    else:
                        output.append(self._buffer)
                        self._buffer = ""
                    break
                if start_idx > 0:
                    output.append(self._buffer[:start_idx])
                self._buffer = self._buffer[start_idx + len("<think>") :]
                self._in_think = True

        return "".join(output)

    def flush(self) -> str:
        if self._in_think:
            self._buffer = ""
            return ""
        rem = self._buffer
        self._buffer = ""
        return rem


def classify_antigravity_error(raw: str) -> tuple[str, str]:
    """Map raw Antigravity CLI / ACP errors into structured, actionable app error codes."""
    text = (raw or "").strip()
    lower = text.lower()

    if any(tok in lower for tok in ("agy_not_installed", "not found", "filenotfounderror", "no such file")):
        return (
            "agy_not_installed",
            "Antigravity CLI ('agy') was not found on this device. Install Antigravity and sign in via Settings -> AI & Research.",
        )
    if any(
        tok in lower
        for tok in (
            "tool_blocked",
            "disallowed tool",
            "permission requests are disabled",
            "tool permission blocked",
        )
    ):
        return (
            "tool_blocked",
            "Antigravity attempted a disallowed tool call and was stopped by iLearner's strict sandbox.",
        )
    if any(
        tok in lower
        for tok in (
            "unauthenticated",
            "not signed in",
            "not logged in",
            "please sign in",
            "login required",
            "auth",
            "token expired",
            "invalid credentials",
            "401",
            "agy login",
        )
    ):
        return (
            "auth_error",
            "Antigravity Cloud session is not signed in. Click 'Sign In with Antigravity' in Settings -> AI & Research.",
        )
    if any(
        tok in lower
        for tok in (
            "quota",
            "429",
            "capacity",
            "cooldown",
            "rate limit",
            "resource exhausted",
            "resource_exhausted",
            "too many requests",
        )
    ):
        return (
            "rate_limit",
            "Antigravity model quota or capacity limit reached. Switch to another Antigravity model in Settings or retry shortly.",
        )
    if any(
        tok in lower
        for tok in ("unknown model", "model not found", "unavailable model", "invalid model", "unsupported model")
    ):
        return (
            "bad_request",
            "Selected Antigravity model is unavailable. Pick another model in Settings -> AI & Research.",
        )
    if any(tok in lower for tok in ("timed out", "timeout", "timeouterror")):
        return (
            "timeout",
            "Antigravity Cloud request timed out. Please try again.",
        )

    snippet = text[:240] if text else "Unknown Antigravity error."
    return ("provider_error", f"Antigravity Cloud error: {snippet}")


def format_messages_for_acp(messages: list[dict[str, str]]) -> str:
    """Convert chat-style messages into a single structured prompt string for `session/prompt`."""
    system_parts: list[str] = []
    turns: list[tuple[str, str]] = []

    for msg in messages:
        role = str(msg.get("role", "user")).strip().lower()
        content = str(msg.get("content", "")).strip()
        if not content:
            continue
        if role == "system":
            system_parts.append(content)
        elif role == "assistant":
            turns.append(("Assistant", content))
        else:
            turns.append(("User", content))

    sections: list[str] = []
    if system_parts:
        sections.append("### System Instructions\n" + "\n\n".join(system_parts))

    if len(turns) == 1 and turns[0][0] == "User":
        sections.append(turns[0][1])
    elif turns:
        convo_lines = [f"{speaker}:\n{body}" for speaker, body in turns]
        sections.append("### Conversation\n" + "\n\n".join(convo_lines))

    return "\n\n".join(sections).strip() or "Respond helpfully."


async def _run_agy_command(*args: str, timeout_s: float = 10.0) -> tuple[int, str, str]:
    exe = find_agy_executable()
    if not exe:
        raise FileNotFoundError("agy_not_installed")

    proc = await asyncio.create_subprocess_exec(
        exe,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=sanitized_agy_env(),
        creationflags=_creationflags(),
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except asyncio.TimeoutError:
        try:
            proc.kill()
        except OSError:
            pass
        await proc.wait()
        raise TimeoutError(f"agy {' '.join(args)} timed out")

    return (
        int(proc.returncode or 0),
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


def parse_models_output(stdout: str) -> list[tuple[str, str, bool]]:
    """Parse tab-separated `id\\tlabel` lines from `agy models`."""
    results: list[tuple[str, str, bool]] = []
    seen: set[str] = set()

    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if "\t" in line:
            model_id, label = line.split("\t", 1)
        elif "  " in line:
            parts = re.split(r"\s{2,}", line, maxsplit=1)
            model_id, label = parts[0], parts[1] if len(parts) > 1 else parts[0]
        else:
            model_id, label = line, line

        model_id = model_id.strip()
        label = label.strip() or model_id
        if not model_id or model_id.lower() in ("id", "model", "models"):
            continue
        if model_id.startswith("-") or " " in model_id:
            continue
        if model_id in seen:
            continue
        seen.add(model_id)
        results.append((model_id, label, model_id in _RECOMMENDED_MODEL_IDS))

    return results


def parse_usage_output(stdout: str) -> list[dict[str, Any]]:
    """Parse tab-separated or pipe-delimited quota rows from `agy usage`."""
    items: list[dict[str, Any]] = []
    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("-") or line.startswith("="):
            continue
        sep = "\t" if "\t" in line else ("|" if "|" in line else None)
        if sep is not None:
            parts = [p.strip() for p in line.split(sep) if p.strip()]
            if not parts:
                continue
            joined_lower = " ".join(parts).lower()
            if "remaining" in joined_lower and not _PERCENT_RE.search(line):
                continue
            group = parts[0]
            window = parts[1] if len(parts) > 1 else "Quota"
            pct: int | None = None
            reset_info: str | None = None
            for part in parts[1:]:
                m = _PERCENT_RE.search(part)
                if m and pct is None:
                    pct = max(0, min(100, int(m.group(1))))
                elif part != window:
                    reset_info = part if reset_info is None else f"{reset_info} · {part}"
            if pct is not None:
                items.append(
                    {
                        "group": group,
                        "window": window,
                        "remaining_percent": pct,
                        "reset_info": reset_info,
                        "raw_line": line,
                    }
                )
        elif _PERCENT_RE.search(line):
            m = _PERCENT_RE.search(line)
            pct = max(0, min(100, int(m.group(1)))) if m else None
            items.append(
                {
                    "group": "Antigravity",
                    "window": line,
                    "remaining_percent": pct,
                    "reset_info": None,
                    "raw_line": line,
                }
            )
    return items


async def fetch_live_models() -> list[tuple[str, str, bool]]:
    """Query `agy models` live, falling back to DEFAULT_ANTIGRAVITY_MODELS."""
    try:
        rc, stdout, _stderr = await _run_agy_command("models", timeout_s=10.0)
        if rc == 0:
            parsed = parse_models_output(stdout)
            if parsed:
                return parsed
    except Exception as exc:
        logger.debug("Falling back to default Antigravity models: %s", exc)
    return list(DEFAULT_ANTIGRAVITY_MODELS)


async def fetch_live_usage() -> dict[str, Any]:
    """Query `agy usage` live to determine sign-in status and remaining quota."""
    exe = find_agy_executable()
    if not exe:
        return {"signed_in": False, "quota": [], "raw_error": "agy_not_installed"}
    try:
        rc, stdout, stderr = await _run_agy_command("usage", timeout_s=10.0)
    except Exception as exc:
        return {"signed_in": False, "quota": [], "raw_error": str(exc)}

    combined = f"{stdout}\n{stderr}".strip()
    lower = combined.lower()
    auth_missing = any(
        tok in lower
        for tok in ("sign in", "log in", "login", "unauthenticated", "not authenticated", "no active session")
    )
    if rc != 0 or auth_missing:
        return {"signed_in": False, "quota": [], "raw_error": combined[:300]}

    return {
        "signed_in": True,
        "quota": parse_usage_output(stdout),
        "raw_error": None,
    }


async def get_agy_version(exe: str | None = None) -> str | None:
    target = exe or find_agy_executable()
    if not target:
        return None
    try:
        rc, stdout, stderr = await _run_agy_command("--version", timeout_s=5.0)
        if rc == 0:
            text = (stdout or stderr).strip().splitlines()
            return text[0].strip() if text else None
    except Exception:
        return None
    return None


async def get_antigravity_status() -> dict[str, Any]:
    """Inspect Antigravity CLI installation, version, auth state, and quota."""
    exe = find_agy_executable()
    if not exe:
        return {
            "installed": False,
            "executable_path": None,
            "version": None,
            "signed_in": False,
            "default_model": DEFAULT_ANTIGRAVITY_MODEL,
            "quota": [],
            "message": "Antigravity CLI ('agy') was not found. Install it and click Refresh Status.",
        }

    version, usage = await asyncio.gather(get_agy_version(exe), fetch_live_usage())
    signed_in = bool(usage.get("signed_in"))
    if signed_in:
        msg = "Connected to Antigravity Cloud via your local account (zero API keys)."
    else:
        err_hint = str(usage.get("raw_error") or "").strip()
        msg = (
            "Antigravity CLI is installed, but not signed in yet. Click 'Sign In with Antigravity'."
            if not err_hint
            else f"Sign-in required ({err_hint[:140]})."
        )

    return {
        "installed": True,
        "executable_path": exe,
        "version": version,
        "signed_in": signed_in,
        "default_model": DEFAULT_ANTIGRAVITY_MODEL,
        "quota": usage.get("quota") or [],
        "message": msg,
    }


def launch_antigravity_login() -> dict[str, Any]:
    """Launch `agy login` detached so the user can authenticate in their browser."""
    exe = find_agy_executable()
    if not exe:
        return {
            "started": False,
            "message": "Antigravity CLI ('agy') was not found on this device.",
        }

    env = sanitized_agy_env()
    try:
        if sys.platform == "win32":
            # Open in a visible terminal window on Windows so interactive OAuth/prompts work reliably.
            creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
            subprocess.Popen([exe, "login"], env=env, creationflags=creationflags)
        else:
            subprocess.Popen(
                [exe, "login"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        return {
            "started": True,
            "message": "Launched 'agy login'. Complete sign-in in the browser window, then click Refresh Status.",
        }
    except Exception as exc:
        logger.warning("Failed to launch agy login: %s", exc)
        return {
            "started": False,
            "message": f"Failed to launch 'agy login': {exc}",
        }


class AntigravityACPClient:
    """Warm single-process JSON-RPC 2.0 client speaking `agy acp` over stdio."""

    def __init__(self) -> None:
        self._proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()
        self._next_id = 1
        self._session_id: str | None = None
        self._runtime_dir: Path | None = None
        self._initialized = False

    def _alloc_id(self) -> int:
        val = self._next_id
        self._next_id += 1
        return val

    async def _send_json(self, payload: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise RuntimeError("Antigravity ACP process is not running.")
        line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self._proc.stdin.write(line)
        await self._proc.stdin.drain()

    async def _read_message(self, timeout_s: float) -> dict[str, Any]:
        if self._proc is None or self._proc.stdout is None:
            raise RuntimeError("Antigravity ACP stdout closed.")
        while True:
            raw = await asyncio.wait_for(self._proc.stdout.readline(), timeout=timeout_s)
            if not raw:
                stderr_hint = ""
                if self._proc.stderr is not None:
                    try:
                        err_bytes = await asyncio.wait_for(self._proc.stderr.read(4096), timeout=0.5)
                        stderr_hint = err_bytes.decode("utf-8", errors="replace").strip()
                    except Exception:
                        pass
                raise RuntimeError(f"Antigravity ACP process exited unexpectedly. {stderr_hint}".strip())

            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                logger.debug("Ignoring non-JSON line from agy acp: %s", line[:200])
                continue
            if isinstance(msg, dict):
                return msg

    async def _dispose_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._session_id = None
        self._initialized = False
        if proc is None:
            return
        try:
            if proc.stdin is not None and not proc.stdin.is_closing():
                proc.stdin.close()
        except Exception:
            pass
        if proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except Exception:
                    pass

    async def _rpc_call_locked(
        self,
        method: str,
        params: dict[str, Any],
        timeout_s: float = 30.0,
    ) -> dict[str, Any]:
        req_id = self._alloc_id()
        await self._send_json(
            {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
        )
        while True:
            msg = await self._read_message(timeout_s=timeout_s)
            # Server-initiated request during setup: strictly reject.
            if "method" in msg and "id" in msg and msg.get("id") is not None:
                await self._send_json(
                    {
                        "jsonrpc": "2.0",
                        "id": msg["id"],
                        "error": {
                            "code": -32000,
                            "message": "Permission requests are disabled in iLearner.",
                        },
                    }
                )
                continue
            if msg.get("id") == req_id:
                if "error" in msg and msg["error"] is not None:
                    err_obj = msg["error"]
                    err_msg = (
                        err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
                    )
                    raise RuntimeError(str(err_msg or f"{method} failed"))
                result = msg.get("result")
                return result if isinstance(result, dict) else {}

    async def _ensure_initialized_locked(self) -> None:
        if (
            self._proc is not None
            and self._proc.returncode is None
            and self._initialized
        ):
            return

        await self._dispose_locked()
        exe = find_agy_executable()
        if not exe:
            raise FileNotFoundError("agy_not_installed")

        runtime_dir = ensure_agy_runtime_dir()
        self._runtime_dir = runtime_dir

        self._proc = await asyncio.create_subprocess_exec(
            exe,
            "acp",
            "--agent",
            AGENT_NAME,
            "--include-default-customizations=false",
            cwd=str(runtime_dir),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=sanitized_agy_env(),
            limit=10 * 1024 * 1024,
            creationflags=_creationflags(),
        )

        await self._rpc_call_locked(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {},
                "clientInfo": {"name": "ilearner", "version": "2.0.0"},
            },
            timeout_s=30.0,
        )
        self._initialized = True

    async def _rotate_session_locked(self, model_id: str) -> str:
        if self._session_id:
            try:
                await self._rpc_call_locked(
                    "session/close",
                    {"sessionId": self._session_id},
                    timeout_s=5.0,
                )
            except Exception:
                pass
            self._session_id = None

        runtime_dir = self._runtime_dir or ensure_agy_runtime_dir()
        created = await self._rpc_call_locked(
            "session/new",
            {"cwd": str(runtime_dir), "mcpServers": []},
            timeout_s=30.0,
        )
        sid = str(created.get("sessionId") or "").strip()
        if not sid:
            raise RuntimeError("Antigravity ACP did not return a sessionId.")
        self._session_id = sid

        if model_id:
            await self._rpc_call_locked(
                "session/set_model",
                {"sessionId": sid, "modelId": model_id},
                timeout_s=15.0,
            )
        return sid

    async def _cancel_session_locked(self, sid: str) -> None:
        try:
            await self._send_json(
                {
                    "jsonrpc": "2.0",
                    "method": "session/cancel",
                    "params": {"sessionId": sid},
                }
            )
        except Exception:
            pass

    async def stream_prompt(
        self,
        prompt_text: str,
        model_id: str,
        timeout_s: float = 180.0,
    ) -> AsyncIterator[str]:
        """Run one isolated prompt turn on the warm `agy acp` process, yielding text deltas."""
        think_filter = _ThinkTagFilter()
        async with self._lock:
            sid: str | None = None
            try:
                await self._ensure_initialized_locked()
                sid = await self._rotate_session_locked(model_id or DEFAULT_ANTIGRAVITY_MODEL)

                prompt_id = self._alloc_id()
                await self._send_json(
                    {
                        "jsonrpc": "2.0",
                        "id": prompt_id,
                        "method": "session/prompt",
                        "params": {
                            "sessionId": sid,
                            "prompt": [{"type": "text", "text": prompt_text}],
                        },
                    }
                )

                while True:
                    msg = await self._read_message(timeout_s=timeout_s)

                    # Reject any server-initiated RPC (e.g. session/request_permission)
                    if "method" in msg and "id" in msg and msg.get("id") is not None:
                        await self._send_json(
                            {
                                "jsonrpc": "2.0",
                                "id": msg["id"],
                                "error": {
                                    "code": -32000,
                                    "message": "Permission requests are disabled in iLearner.",
                                },
                            }
                        )
                        if sid:
                            await self._cancel_session_locked(sid)
                        raise RuntimeError("Tool permission blocked")

                    method = msg.get("method")
                    if method == "session/update":
                        params = msg.get("params") or {}
                        update = params.get("update") if isinstance(params, dict) else None
                        if isinstance(update, dict):
                            kind = str(update.get("sessionUpdate") or "")
                            if kind in ("tool_call", "tool_call_update"):
                                if sid:
                                    await self._cancel_session_locked(sid)
                                raise RuntimeError(f"Disallowed tool call: {kind}")
                            if kind == "agent_message_chunk":
                                content = update.get("content")
                                if isinstance(content, dict) and content.get("type") == "text":
                                    raw_text = str(content.get("text") or "")
                                    filtered = think_filter.push(raw_text)
                                    if filtered:
                                        yield filtered
                        continue

                    if msg.get("id") == prompt_id:
                        if "error" in msg and msg["error"] is not None:
                            err_obj = msg["error"]
                            err_msg = (
                                err_obj.get("message")
                                if isinstance(err_obj, dict)
                                else str(err_obj)
                            )
                            raise RuntimeError(str(err_msg or "Antigravity prompt failed"))
                        tail = think_filter.flush()
                        if tail:
                            yield tail
                        break
            except asyncio.CancelledError:
                if sid:
                    await self._cancel_session_locked(sid)
                await self._dispose_locked()
                raise
            except (BrokenPipeError, ConnectionResetError, EOFError, TimeoutError):
                await self._dispose_locked()
                raise
            except Exception as exc:
                err_lower = str(exc).lower()
                if "exited unexpectedly" in err_lower or "tool" in err_lower:
                    await self._dispose_locked()
                raise

    async def shutdown(self) -> None:
        async with self._lock:
            await self._dispose_locked()


_ACP_CLIENT = AntigravityACPClient()


def get_acp_client() -> AntigravityACPClient:
    return _ACP_CLIENT


async def shutdown_antigravity_client() -> None:
    await _ACP_CLIENT.shutdown()
