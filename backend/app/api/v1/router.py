"""Version 1 of the API. A breaking change later goes in /api/v2 without disturbing v1 clients."""

from fastapi import APIRouter

from app.api.v1.routes import analytics, auth, inbox, integrations, jobs

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(jobs.router)
api_router.include_router(inbox.router)
api_router.include_router(integrations.router)
api_router.include_router(analytics.router)
