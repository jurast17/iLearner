from fastapi import APIRouter

from app.api import (
    chat,
    documents,
    health,
    presentations,
    profiles,
    projects,
    providers,
    research,
    system,
    user_profile,
    verification,
    writing,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(system.router)
api_router.include_router(user_profile.router)
api_router.include_router(projects.router)
api_router.include_router(documents.router)
api_router.include_router(providers.router)
api_router.include_router(chat.router)
api_router.include_router(profiles.router)
api_router.include_router(research.router)
api_router.include_router(writing.router)
api_router.include_router(verification.router)
api_router.include_router(presentations.router)
