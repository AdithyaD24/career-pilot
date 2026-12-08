"""Application entry point: `uvicorn app.main:app`.

`create_app()` assembles the app from its parts: settings, logging,
middleware, error handlers and routers. Each part lives in its own module.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, register_middleware
from app.db.seed import seed_demo_data

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Runs once at startup (before `yield`) and once at shutdown (after it).

    The schema is NOT created here: run `alembic upgrade head` before starting the app.
    """
    settings = get_settings()
    logger.info("Starting %s v%s (%s)", settings.app_name, settings.app_version, settings.environment)
    if settings.is_production and not settings.smtp_host:
        logger.warning("SMTP_HOST is not set: password reset emails will NOT be delivered")
    if settings.seed_demo_data:
        seed_demo_data()
    yield
    logger.info("Shutting down")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Job application pipeline and skill-matching API.",
        lifespan=lifespan,
        docs_url="/docs" if settings.show_docs else None,
        redoc_url="/redoc" if settings.show_docs else None,
        openapi_url="/openapi.json" if settings.show_docs else None,
    )

    register_middleware(app)
    # CORS is added last so it wraps everything, including error responses.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        # Cookies (the session) are only sent cross-origin when credentials are allowed,
        # which in turn requires an explicit list of origins (never "*").
        allow_credentials=True,
        allow_headers=["Content-Type", "Authorization", "X-CSRF-Token", REQUEST_ID_HEADER],
        # Content-Disposition carries the file name of CSV downloads; Retry-After the wait on a 429.
        expose_headers=[REQUEST_ID_HEADER, "Content-Disposition", "Retry-After"],
    )
    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(api_router)
    return app


app = create_app()
