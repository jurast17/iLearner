from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models.chat import ChatMessage
from app.models.provider import AgentModelConfig, AIProvider
from app.models.research_provider import ResearchProviderConfig
from app.schemas.provider import (
    AgentConfigBatchUpdate,
    AgentConfigRead,
    AntigravityLoginResponse,
    AntigravityQuotaItem,
    AntigravityStatusRead,
    ModelInfo,
    ModelUsageItem,
    ProviderName,
    ProviderRead,
    ProviderTestResult,
    ProviderUpsert,
    ResearchProviderName,
    ResearchProviderRead,
    ResearchProviderUpsert,
    UsageSummary,
)
from app.services.ai_service import (
    AGENT_ROLES,
    PROVIDER_CATALOG,
    list_models_for_provider,
    resolve_model_for_role,
    test_provider_connection,
)
from app.services.antigravity_service import (
    fetch_live_usage,
    get_antigravity_status,
    launch_antigravity_login,
)
from app.services.crypto_service import decrypt_secret, encrypt_secret, mask_secret

router = APIRouter(tags=["ai-providers"])


def _to_provider_read(pname: ProviderName, record: AIProvider | None) -> ProviderRead:
    meta = PROVIDER_CATALOG[pname]
    return ProviderRead(
        id=record.id if record else None,
        provider_name=pname,
        display_name=meta["display_name"],
        is_configured=True,
        is_active=True,
        masked_api_key=None,
        base_url=None,
        is_external=bool(meta["is_external"]),
        requires_api_key=False,
        updated_at=record.updated_at if record else None,
    )


@router.get("/providers", response_model=list[ProviderRead])
def list_providers(db: Session = Depends(get_db)) -> list[ProviderRead]:
    """List the active AI provider (Antigravity Cloud wrapper, zero API keys)."""
    record = db.execute(
        select(AIProvider).where(AIProvider.provider_name == "antigravity")
    ).scalar_one_or_none()
    return [_to_provider_read("antigravity", record)]


@router.post("/providers", response_model=ProviderRead)
def upsert_provider(payload: ProviderUpsert, db: Session = Depends(get_db)) -> ProviderRead:
    """Ensure the Antigravity Cloud provider record exists (never stores LLM API keys)."""
    del payload
    record = db.execute(
        select(AIProvider).where(AIProvider.provider_name == "antigravity")
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if record is None:
        record = AIProvider(
            provider_name="antigravity",
            is_active=True,
            encrypted_api_key=None,
            base_url=None,
            created_at=now,
            updated_at=now,
        )
        db.add(record)
    else:
        record.is_active = True
        record.encrypted_api_key = None
        record.base_url = None
        record.updated_at = now
    db.commit()
    db.refresh(record)
    return _to_provider_read("antigravity", record)


@router.post("/providers/{provider_name}/test", response_model=ProviderTestResult)
async def test_provider(provider_name: ProviderName, db: Session = Depends(get_db)) -> ProviderTestResult:
    """Execute a live lightweight Antigravity Cloud ACP ping."""
    del provider_name
    record = db.execute(
        select(AIProvider).where(AIProvider.provider_name == "antigravity")
    ).scalar_one_or_none()
    return await test_provider_connection(record)


@router.get("/providers/{provider_name}/models", response_model=list[ModelInfo])
async def get_provider_models(provider_name: ProviderName, db: Session = Depends(get_db)) -> list[ModelInfo]:
    """List live or curated models from Antigravity Cloud."""
    del provider_name
    record = db.execute(
        select(AIProvider).where(AIProvider.provider_name == "antigravity")
    ).scalar_one_or_none()
    return await list_models_for_provider("antigravity", record)


# ---------------------------------------------------------------------------
# Dedicated Antigravity Cloud Wrapper endpoints
# ---------------------------------------------------------------------------


@router.get("/antigravity/status", response_model=AntigravityStatusRead)
async def antigravity_status() -> AntigravityStatusRead:
    """Check `agy` installation, version, sign-in state, and live quota usage."""
    info = await get_antigravity_status()
    return AntigravityStatusRead.model_validate(info)


@router.post("/antigravity/login", response_model=AntigravityLoginResponse)
def antigravity_login() -> AntigravityLoginResponse:
    """Launch interactive `agy login` for the user's own Antigravity account."""
    result = launch_antigravity_login()
    return AntigravityLoginResponse.model_validate(result)


@router.post("/antigravity/test", response_model=ProviderTestResult)
async def antigravity_test() -> ProviderTestResult:
    """Run a live ping turn against the warm `agy acp` subprocess."""
    return await test_provider_connection(None)


@router.get("/antigravity/models", response_model=list[ModelInfo])
async def antigravity_models() -> list[ModelInfo]:
    """Return available Antigravity Cloud models queried live from `agy models`."""
    return await list_models_for_provider("antigravity", None)


@router.get("/antigravity/usage", response_model=list[AntigravityQuotaItem])
async def antigravity_usage() -> list[AntigravityQuotaItem]:
    """Return live Antigravity Cloud quota usage rows from `agy usage`."""
    usage = await fetch_live_usage()
    return [AntigravityQuotaItem.model_validate(item) for item in (usage.get("quota") or [])]


@router.get("/agent-configs", response_model=list[AgentConfigRead])
def get_agent_configs(db: Session = Depends(get_db)) -> list[AgentConfigRead]:
    """Retrieve Antigravity model assignments and effective defaults for all agent roles."""
    configs = db.execute(
        select(AgentModelConfig).options(joinedload(AgentModelConfig.provider))
    ).scalars().all()
    by_role = {cfg.agent_role: cfg for cfg in configs}

    results: list[AgentConfigRead] = []
    for role in AGENT_ROLES:
        cfg = by_role.get(role)
        resolved = resolve_model_for_role(db, role)
        has_valid_ag = (
            cfg is not None
            and cfg.provider is not None
            and cfg.provider.provider_name == "antigravity"
            and "/" not in (cfg.model_name or "")
        )
        results.append(
            AgentConfigRead(
                agent_role=role,
                provider_id=cfg.provider_id if has_valid_ag and cfg else None,
                provider_name="antigravity" if has_valid_ag else None,
                model_name=cfg.model_name if has_valid_ag and cfg else None,
                temperature=cfg.temperature if cfg else 0.7,
                max_tokens=cfg.max_tokens if cfg else None,
                is_inherited=resolved.is_inherited,
                effective_provider_name=resolved.provider_name,
                effective_model_name=resolved.model_name,
            )
        )
    return results


@router.put("/agent-configs", response_model=list[AgentConfigRead])
def update_agent_configs(payload: AgentConfigBatchUpdate, db: Session = Depends(get_db)) -> list[AgentConfigRead]:
    """Update Antigravity model and parameter assignments for one or more agent roles."""
    provider = db.execute(
        select(AIProvider).where(AIProvider.provider_name == "antigravity")
    ).scalar_one_or_none()
    if provider is None:
        now = datetime.now(timezone.utc)
        provider = AIProvider(
            provider_name="antigravity",
            is_active=True,
            encrypted_api_key=None,
            created_at=now,
            updated_at=now,
        )
        db.add(provider)
        db.flush()

    for item in payload.configs:
        existing = db.execute(
            select(AgentModelConfig).where(AgentModelConfig.agent_role == item.agent_role)
        ).scalar_one_or_none()
        if existing is None:
            existing = AgentModelConfig(
                agent_role=item.agent_role,
                provider_id=provider.id,
                model_name=item.model_name.strip(),
                temperature=item.temperature,
                max_tokens=item.max_tokens,
            )
            db.add(existing)
        else:
            existing.provider_id = provider.id
            existing.model_name = item.model_name.strip()
            existing.temperature = item.temperature
            existing.max_tokens = item.max_tokens

    db.commit()
    return get_agent_configs(db)


@router.get("/usage", response_model=UsageSummary)
def get_usage_summary(db: Session = Depends(get_db)) -> UsageSummary:
    """Aggregate token consumption across assistant messages."""
    totals = db.execute(
        select(
            func.count(ChatMessage.id),
            func.coalesce(func.sum(ChatMessage.prompt_tokens), 0),
            func.coalesce(func.sum(ChatMessage.completion_tokens), 0),
            func.coalesce(func.sum(ChatMessage.estimated_cost_usd), 0.0),
        ).where(ChatMessage.role == "assistant")
    ).one()

    rows = db.execute(
        select(
            ChatMessage.model_used,
            func.count(ChatMessage.id),
            func.coalesce(func.sum(ChatMessage.prompt_tokens), 0),
            func.coalesce(func.sum(ChatMessage.completion_tokens), 0),
            func.coalesce(func.sum(ChatMessage.estimated_cost_usd), 0.0),
        )
        .where(ChatMessage.role == "assistant", ChatMessage.model_used.is_not(None))
        .group_by(ChatMessage.model_used)
        .order_by(func.count(ChatMessage.id).desc())
    ).all()

    return UsageSummary(
        total_messages=int(totals[0] or 0),
        total_prompt_tokens=int(totals[1] or 0),
        total_completion_tokens=int(totals[2] or 0),
        total_estimated_cost_usd=round(float(totals[3] or 0.0), 6),
        by_model=[
            ModelUsageItem(
                model_used=str(r[0]),
                message_count=int(r[1] or 0),
                prompt_tokens=int(r[2] or 0),
                completion_tokens=int(r[3] or 0),
                estimated_cost_usd=round(float(r[4] or 0.0), 6),
            )
            for r in rows
        ],
    )


RESEARCH_PROVIDER_CATALOG: dict[ResearchProviderName, dict[str, object]] = {
    "openalex": {"display_name": "OpenAlex", "requires_api_key": True},
    "crossref": {"display_name": "Crossref", "requires_api_key": False},
    "semantic_scholar": {"display_name": "Semantic Scholar", "requires_api_key": True},
}


def _to_research_provider_read(
    pname: ResearchProviderName,
    record: ResearchProviderConfig | None,
) -> ResearchProviderRead:
    meta = RESEARCH_PROVIDER_CATALOG[pname]
    masked: str | None = None
    if record and record.encrypted_api_key:
        try:
            masked = mask_secret(decrypt_secret(record.encrypted_api_key))
        except ValueError:
            masked = "****"

    has_key = bool(record and record.encrypted_api_key)
    has_email = bool(record and record.contact_email)
    return ResearchProviderRead(
        provider_name=pname,
        display_name=str(meta["display_name"]),
        is_configured=has_key or has_email,
        is_active=record.is_active if record else True,
        masked_api_key=masked,
        contact_email=record.contact_email if record else None,
        requires_api_key=bool(meta["requires_api_key"]),
        updated_at=record.updated_at if record else None,
    )


@router.get("/research-providers", response_model=list[ResearchProviderRead])
def list_research_providers(db: Session = Depends(get_db)) -> list[ResearchProviderRead]:
    """List research API configurations (OpenAlex, Crossref, Semantic Scholar) with masked keys."""
    records = db.execute(select(ResearchProviderConfig)).scalars().all()
    by_name = {r.provider_name: r for r in records}
    return [_to_research_provider_read(pname, by_name.get(pname)) for pname in RESEARCH_PROVIDER_CATALOG]


@router.post("/research-providers", response_model=ResearchProviderRead)
def upsert_research_provider(
    payload: ResearchProviderUpsert,
    db: Session = Depends(get_db),
) -> ResearchProviderRead:
    """Save or update encrypted OpenAlex/Semantic Scholar key or Crossref polite email."""
    record = db.execute(
        select(ResearchProviderConfig).where(
            ResearchProviderConfig.provider_name == payload.provider_name
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if record is None:
        record = ResearchProviderConfig(
            provider_name=payload.provider_name,
            contact_email=payload.contact_email.strip() if payload.contact_email else None,
            is_active=payload.is_active,
            updated_at=now,
        )
        db.add(record)
    else:
        record.is_active = payload.is_active
        if payload.contact_email is not None:
            record.contact_email = payload.contact_email.strip() or None
        record.updated_at = now

    if payload.clear_api_key:
        record.encrypted_api_key = None
    elif payload.api_key is not None and payload.api_key.strip():
        record.encrypted_api_key = encrypt_secret(payload.api_key)

    db.commit()
    db.refresh(record)
    return _to_research_provider_read(payload.provider_name, record)
