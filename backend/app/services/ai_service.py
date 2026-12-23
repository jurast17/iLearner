from __future__ import annotations

import json
import re
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.provider import AgentModelConfig, AIProvider
from app.schemas.provider import AgentRole, ModelInfo, ProviderName, ProviderTestResult
from app.services.antigravity_service import (
    DEFAULT_ACADEMIC_MODEL,
    DEFAULT_ANTIGRAVITY_MODEL,
    DEFAULT_ANTIGRAVITY_MODELS,
    classify_antigravity_error,
    fetch_live_models,
    format_messages_for_acp,
    get_acp_client,
    strip_think_blocks,
)
from app.utils.logging import redact_secrets

TSchema = TypeVar("TSchema", bound=BaseModel)

PROVIDER_CATALOG: dict[ProviderName, dict[str, Any]] = {
    "antigravity": {
        "display_name": "Antigravity Cloud",
        "is_external": True,
        "requires_api_key": False,
        "default_base_url": None,
        "models": DEFAULT_ANTIGRAVITY_MODELS,
    },
}

AGENT_ROLES: tuple[AgentRole, ...] = ("general", "research", "writing", "evaluation", "creative")
PROVIDER_PRIORITY: tuple[ProviderName, ...] = ("antigravity",)


@dataclass
class ResolvedModelConfig:
    agent_role: AgentRole
    provider_name: ProviderName
    model_name: str
    api_key: str | None
    base_url: str | None
    temperature: float
    max_tokens: int | None
    is_external: bool
    is_inherited: bool


def is_provider_configured(_provider: AIProvider | None = None) -> bool:
    """Antigravity Cloud requires no stored API key."""
    return True


def get_default_model(_provider_name: ProviderName = "antigravity") -> str:
    return DEFAULT_ANTIGRAVITY_MODEL


def get_default_model_for_role(
    _provider_name: ProviderName,
    role: AgentRole,
) -> str:
    """Return sensible default Antigravity model for each academic agent role."""
    if role in ("writing", "evaluation", "creative"):
        return DEFAULT_ACADEMIC_MODEL
    return DEFAULT_ANTIGRAVITY_MODEL


def _is_valid_antigravity_model(model_name: str | None) -> bool:
    if not model_name or not model_name.strip():
        return False
    # Ignore legacy LiteLLM slash-prefixed model names (gemini/..., ollama/..., openrouter/..., anthropic/...)
    return "/" not in model_name


def resolve_model_for_role(db: Session, role: AgentRole) -> ResolvedModelConfig:
    """Resolve explicit Antigravity role config, falling back to 'general' or role defaults."""
    configs = db.execute(
        select(AgentModelConfig).options(joinedload(AgentModelConfig.provider))
    ).scalars().all()
    by_role = {cfg.agent_role: cfg for cfg in configs}

    def _to_resolved(cfg: AgentModelConfig, inherited: bool) -> ResolvedModelConfig | None:
        provider = cfg.provider
        if not provider or not provider.is_active:
            return None
        if provider.provider_name != "antigravity":
            return None
        if not _is_valid_antigravity_model(cfg.model_name):
            return None
        return ResolvedModelConfig(
            agent_role=role,
            provider_name="antigravity",
            model_name=cfg.model_name.strip(),
            api_key=None,
            base_url=None,
            temperature=cfg.temperature,
            max_tokens=cfg.max_tokens,
            is_external=True,
            is_inherited=inherited,
        )

    if role in by_role:
        resolved = _to_resolved(by_role[role], inherited=False)
        if resolved is not None:
            return resolved

    if role != "general" and "general" in by_role:
        resolved = _to_resolved(by_role["general"], inherited=True)
        if resolved is not None:
            return resolved

    return ResolvedModelConfig(
        agent_role=role,
        provider_name="antigravity",
        model_name=get_default_model_for_role("antigravity", role),
        api_key=None,
        base_url=None,
        temperature=0.7,
        max_tokens=None,
        is_external=True,
        is_inherited=True,
    )


def map_ai_error(exc: Exception) -> tuple[str, str]:
    """Translate Antigravity CLI / ACP exceptions into safe structured error codes and messages."""
    raw = redact_secrets(str(exc) or type(exc).__name__)
    return classify_antigravity_error(raw)


# Backwards-compatible alias for existing route imports.
map_litellm_error = map_ai_error


def estimate_cost_usd(_model_name: str, _prompt_tokens: int, _completion_tokens: int) -> float:
    """Antigravity Cloud runs on the user's Antigravity account subscription (no per-token API bill)."""
    return 0.0


def _approx_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, len(text) // 4)


def _extract_json_payload(raw_text: str) -> dict[str, Any]:
    cleaned = strip_think_blocks(raw_text)
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
    raise ValueError("Model response did not contain a valid JSON object.")


class BaseInferenceAdapter(ABC):
    """Decoupled inference interface backed by Antigravity Cloud ACP."""

    @abstractmethod
    async def test_connection(self, provider: AIProvider | None = None) -> ProviderTestResult:
        """Verify Antigravity Cloud connectivity and authentication."""

    @abstractmethod
    async def list_models(
        self,
        provider_name: ProviderName = "antigravity",
        provider_record: AIProvider | None = None,
    ) -> list[ModelInfo]:
        """List available Antigravity Cloud models."""

    @abstractmethod
    async def generate(
        self,
        *,
        messages: list[dict[str, str]],
        config: ResolvedModelConfig,
    ) -> dict[str, Any]:
        """Run a non-streaming completion."""

    @abstractmethod
    async def generate_structured(
        self,
        *,
        messages: list[dict[str, str]],
        config: ResolvedModelConfig,
        schema_model: type[TSchema],
    ) -> tuple[TSchema, dict[str, Any]]:
        """Run a completion constrained to a Pydantic JSON schema."""

    @abstractmethod
    def stream_generate(
        self,
        *,
        messages: list[dict[str, str]],
        config: ResolvedModelConfig,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield streaming text delta and usage events."""


class AntigravityACPAdapter(BaseInferenceAdapter):
    """Zero-API-key inference adapter backed by a warm `agy acp` subprocess."""

    async def list_models(
        self,
        provider_name: ProviderName = "antigravity",
        provider_record: AIProvider | None = None,
    ) -> list[ModelInfo]:
        del provider_name, provider_record
        entries = await fetch_live_models()
        return [
            ModelInfo(
                id=model_id,
                name=display_name,
                provider_name="antigravity",
                is_recommended=recommended,
            )
            for model_id, display_name, recommended in entries
        ]

    async def test_connection(self, provider: AIProvider | None = None) -> ProviderTestResult:
        del provider
        model_name = DEFAULT_ANTIGRAVITY_MODEL
        config = ResolvedModelConfig(
            agent_role="general",
            provider_name="antigravity",
            model_name=model_name,
            api_key=None,
            base_url=None,
            temperature=0.0,
            max_tokens=16,
            is_external=True,
            is_inherited=False,
        )
        started = time.perf_counter()
        try:
            prompt = format_messages_for_acp([{"role": "user", "content": "Reply with exactly: OK"}])
            chunks: list[str] = []
            async for delta in get_acp_client().stream_prompt(prompt, model_name, timeout_s=30.0):
                chunks.append(delta)
            latency_ms = int((time.perf_counter() - started) * 1000)
            reply_preview = "".join(chunks).strip()[:40] or "OK"
            return ProviderTestResult(
                ok=True,
                provider_name="antigravity",
                model_tested=model_name,
                latency_ms=latency_ms,
                message=f"Connected to Antigravity Cloud via {model_name} ({latency_ms} ms): {reply_preview}",
            )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            error_code, message = map_ai_error(exc)
            return ProviderTestResult(
                ok=False,
                provider_name="antigravity",
                model_tested=model_name,
                latency_ms=latency_ms,
                message=message,
                error_code=error_code,
            )

    async def generate(
        self,
        *,
        messages: list[dict[str, str]],
        config: ResolvedModelConfig,
    ) -> dict[str, Any]:
        prompt = format_messages_for_acp(messages)
        chunks: list[str] = []
        async for delta in get_acp_client().stream_prompt(prompt, config.model_name):
            chunks.append(delta)
        content = strip_think_blocks("".join(chunks))
        return {
            "content": content,
            "model_used": config.model_name,
            "prompt_tokens": _approx_tokens(prompt),
            "completion_tokens": _approx_tokens(content),
            "estimated_cost_usd": 0.0,
        }

    async def generate_structured(
        self,
        *,
        messages: list[dict[str, str]],
        config: ResolvedModelConfig,
        schema_model: type[TSchema],
    ) -> tuple[TSchema, dict[str, Any]]:
        schema_hint = json.dumps(schema_model.model_json_schema(), ensure_ascii=False)
        structured_messages = list(messages)
        structured_messages.append(
            {
                "role": "system",
                "content": (
                    "Return ONLY a single valid JSON object (no markdown fences, no commentary) "
                    f"conforming strictly to this JSON Schema:\n{schema_hint}"
                ),
            }
        )

        first = await self.generate(messages=structured_messages, config=config)
        total_prompt = int(first.get("prompt_tokens", 0) or 0)
        total_completion = int(first.get("completion_tokens", 0) or 0)
        raw_content = str(first.get("content", ""))

        try:
            payload = _extract_json_payload(raw_content)
            validated = schema_model.model_validate(payload)
            return validated, {
                "model_used": config.model_name,
                "prompt_tokens": total_prompt,
                "completion_tokens": total_completion,
                "estimated_cost_usd": 0.0,
            }
        except (ValueError, json.JSONDecodeError, ValidationError) as parse_err:
            # One automatic repair attempt with the validation error.
            repair_messages = [
                *structured_messages,
                {"role": "assistant", "content": raw_content[:6000]},
                {
                    "role": "user",
                    "content": (
                        "Your previous output could not be parsed or failed schema validation:\n"
                        f"{str(parse_err)[:1000]}\n"
                        "Return ONLY a single corrected valid JSON object matching the exact JSON Schema."
                    ),
                },
            ]
            repaired = await self.generate(messages=repair_messages, config=config)
            total_prompt += int(repaired.get("prompt_tokens", 0) or 0)
            total_completion += int(repaired.get("completion_tokens", 0) or 0)
            repaired_content = str(repaired.get("content", ""))
            payload = _extract_json_payload(repaired_content)
            validated = schema_model.model_validate(payload)
            return validated, {
                "model_used": config.model_name,
                "prompt_tokens": total_prompt,
                "completion_tokens": total_completion,
                "estimated_cost_usd": 0.0,
            }

    async def stream_generate(
        self,
        *,
        messages: list[dict[str, str]],
        config: ResolvedModelConfig,
    ) -> AsyncIterator[dict[str, Any]]:
        prompt = format_messages_for_acp(messages)
        collected: list[str] = []
        async for text in get_acp_client().stream_prompt(prompt, config.model_name):
            if text:
                collected.append(text)
                yield {"type": "delta", "content": text}

        full_text = "".join(collected)
        yield {
            "type": "usage",
            "model_used": config.model_name,
            "prompt_tokens": _approx_tokens(prompt),
            "completion_tokens": _approx_tokens(full_text),
            "estimated_cost_usd": 0.0,
        }


_DEFAULT_ADAPTER = AntigravityACPAdapter()


def get_inference_adapter() -> BaseInferenceAdapter:
    """Return the active inference adapter (AntigravityACPAdapter)."""
    return _DEFAULT_ADAPTER


async def list_models_for_provider(
    provider_name: ProviderName = "antigravity",
    provider_record: AIProvider | None = None,
) -> list[ModelInfo]:
    return await get_inference_adapter().list_models(provider_name, provider_record)


async def test_provider_connection(provider: AIProvider | None = None) -> ProviderTestResult:
    return await get_inference_adapter().test_connection(provider)


async def generate(
    *,
    messages: list[dict[str, str]],
    config: ResolvedModelConfig,
) -> dict[str, Any]:
    return await get_inference_adapter().generate(messages=messages, config=config)


async def generate_structured(
    *,
    messages: list[dict[str, str]],
    config: ResolvedModelConfig,
    schema_model: type[TSchema],
) -> tuple[TSchema, dict[str, Any]]:
    return await get_inference_adapter().generate_structured(
        messages=messages,
        config=config,
        schema_model=schema_model,
    )


async def stream_generate(
    *,
    messages: list[dict[str, str]],
    config: ResolvedModelConfig,
) -> AsyncIterator[dict[str, Any]]:
    async for event in get_inference_adapter().stream_generate(messages=messages, config=config):
        yield event
