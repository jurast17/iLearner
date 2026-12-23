import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models.chat import ChatMessage
from app.models.document import ProjectDocument
from app.models.project import Project
from app.schemas.chat import ChatMessageRead, ChatStreamRequest
from app.services.ai_service import map_litellm_error, resolve_model_for_role, stream_generate
from app.utils.errors import AppError

logger = logging.getLogger("ilearner.chat")
router = APIRouter(prefix="/projects/{project_id}/chat", tags=["chat"])

MAX_DOCUMENT_CONTEXT_CHARS = 60000
MAX_HISTORY_MESSAGES = 20


def _sse_event(event_name: str, payload: dict[str, object]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _get_project_or_404(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise AppError("Project not found.", code="project_not_found", status_code=404)
    return project


def _build_document_context(docs: list[ProjectDocument]) -> tuple[str, list[str]]:
    if not docs:
        return "", []
    blocks: list[str] = []
    included_names: list[str] = []
    remaining = MAX_DOCUMENT_CONTEXT_CHARS

    for doc in docs:
        text = (doc.extracted_text or "").strip()
        if not text:
            continue
        if remaining <= 0:
            break
        snippet = text[:remaining]
        if len(text) > remaining:
            snippet += "\n...[truncated due to context budget]"
        blocks.append(f"### Document: {doc.original_filename} ({doc.file_type.upper()})\n{snippet}")
        included_names.append(doc.original_filename)
        remaining -= len(snippet)

    return "\n\n".join(blocks), included_names


def _build_system_prompt(project: Project, doc_context: str) -> str:
    base = (
        "You are iLearner, an academic productivity assistant. "
        f"Project title: '{project.title}'. Academic mode: '{project.academic_mode}'. "
        f"Preferred language: '{project.language}'. "
        "Provide accurate, well-structured academic assistance grounded in the user's uploaded project documents when provided."
    )
    if project.description:
        base += f"\nProject description: {project.description}"
    if doc_context:
        base += (
            "\n\nAttached project documents (use these as primary shared context and cite filenames when referencing them):\n\n"
            f"{doc_context}"
        )
    return base


@router.get("", response_model=list[ChatMessageRead])
def get_chat_history(project_id: str, db: Session = Depends(get_db)) -> list[ChatMessageRead]:
    """Retrieve persisted chat history for a project ordered chronologically."""
    _get_project_or_404(db, project_id)
    messages = db.execute(
        select(ChatMessage)
        .where(ChatMessage.project_id == project_id)
        .order_by(ChatMessage.created_at.asc())
    ).scalars().all()
    return [ChatMessageRead.model_validate(msg) for msg in messages]


@router.post("/stream")
async def stream_chat(
    project_id: str,
    payload: ChatStreamRequest,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Append document context, stream AI completion via SSE, and persist usage to SQLite."""
    project = _get_project_or_404(db, project_id)
    config = resolve_model_for_role(db, payload.agent_role)

    docs: list[ProjectDocument] = []
    if payload.include_documents:
        stmt = (
            select(ProjectDocument)
            .where(ProjectDocument.project_id == project_id)
            .order_by(ProjectDocument.uploaded_at.asc())
        )
        if payload.document_ids:
            stmt = stmt.where(ProjectDocument.id.in_(payload.document_ids))
        docs = list(db.execute(stmt).scalars().all())

    doc_context, included_doc_names = _build_document_context(docs)
    system_prompt = _build_system_prompt(project, doc_context)

    prior_desc = db.execute(
        select(ChatMessage)
        .where(ChatMessage.project_id == project_id, ChatMessage.role.in_(("user", "assistant")))
        .order_by(ChatMessage.created_at.desc())
        .limit(MAX_HISTORY_MESSAGES)
    ).scalars().all()
    history_messages = [
        {"role": msg.role, "content": msg.content} for msg in reversed(prior_desc)
    ]

    user_content = payload.content.strip()
    now = datetime.now(timezone.utc)
    user_msg = ChatMessage(
        project_id=project_id,
        role="user",
        content=user_content,
        created_at=now,
    )
    project.updated_at = now
    db.add(user_msg)
    db.commit()
    db.refresh(user_msg)

    llm_messages = [{"role": "system", "content": system_prompt}, *history_messages, {"role": "user", "content": user_content}]

    async def event_generator() -> AsyncIterator[str]:
        yield _sse_event(
            "meta",
            {
                "user_message_id": user_msg.id,
                "provider_name": config.provider_name,
                "model_used": config.model_name,
                "agent_role": payload.agent_role,
                "is_external": config.is_external,
                "included_documents": included_doc_names,
            },
        )

        collected_chunks: list[str] = []
        prompt_tokens = 0
        completion_tokens = 0
        estimated_cost_usd = 0.0

        try:
            async for item in stream_generate(messages=llm_messages, config=config):
                if item["type"] == "delta":
                    text_delta = str(item["content"])
                    collected_chunks.append(text_delta)
                    yield _sse_event("delta", {"content": text_delta})
                elif item["type"] == "usage":
                    prompt_tokens = int(item.get("prompt_tokens", 0) or 0)
                    completion_tokens = int(item.get("completion_tokens", 0) or 0)
                    estimated_cost_usd = float(item.get("estimated_cost_usd", 0.0) or 0.0)

            full_text = "".join(collected_chunks).strip()
            with SessionLocal() as persist_db:
                assistant_msg = ChatMessage(
                    project_id=project_id,
                    role="assistant",
                    content=full_text,
                    model_used=config.model_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    estimated_cost_usd=estimated_cost_usd,
                    created_at=datetime.now(timezone.utc),
                )
                proj = persist_db.get(Project, project_id)
                if proj is not None:
                    proj.updated_at = assistant_msg.created_at
                persist_db.add(assistant_msg)
                persist_db.commit()
                persist_db.refresh(assistant_msg)

                yield _sse_event(
                    "done",
                    {
                        "message_id": assistant_msg.id,
                        "model_used": config.model_name,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "estimated_cost_usd": estimated_cost_usd,
                    },
                )
        except Exception as exc:
            error_code, error_message = map_litellm_error(exc)
            logger.warning("Chat stream failed for project %s: %s (%s)", project_id, error_code, error_message)
            yield _sse_event("error", {"code": error_code, "detail": error_message})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
