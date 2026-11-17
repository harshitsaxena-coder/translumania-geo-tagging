"""Application factory."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.core import db
from app.core.config import Settings, get_settings
from app.core.errors import UnhandledErrorMiddleware, register_error_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import BodyLimitMiddleware, RequestContextMiddleware
from app.modules.alerts.router import router as alerts_router
from app.modules.assets.router import router as assets_router
from app.modules.auth.router import router as auth_router
from app.modules.consoles.router import router as consoles_router
from app.modules.exports.router import router as exports_router
from app.modules.health.router import router as health_router
from app.modules.hospitals.router import router as hospitals_router
from app.modules.notifications.channels import email_configured, sms_configured
from app.modules.notifications.service import run_dispatcher
from app.modules.registrations.router import router as registrations_router
from app.modules.settings.router import router as settings_router
from app.modules.stats.router import router as stats_router
from app.modules.tags.router import router as tags_router
from app.modules.uploads.router import router as uploads_router
from app.modules.users.router import router as users_router
from app.modules.visits.router import router as visits_router

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    logger = get_logger("app")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        db.init_engine(settings)
        # Alert email/SMS sender (E11-11): only when a channel is configured and enabled here.
        stop = asyncio.Event()
        sender = None
        if settings.notify_interval_seconds > 0 and (
            email_configured(settings) or sms_configured(settings)
        ):
            sender = asyncio.create_task(run_dispatcher(db.get_sessionmaker(), settings, stop))
        logger.info(
            "startup complete",
            extra={"environment": settings.environment.value, "notifications": sender is not None},
        )
        try:
            yield
        finally:
            stop.set()
            if sender is not None:
                await sender
            await db.dispose_engine()
            logger.info("shutdown complete")

    show_docs = not settings.is_production_like
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if show_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if show_docs else None,
    )

    # Order matters: the last added middleware runs first. Request context must wrap
    # everything so even CORS rejections and errors carry a request ID and are logged.
    # BodyLimitMiddleware is innermost: an oversized body is answered 413 there, whatever the app
    # made of the cut-off body. UnhandledErrorMiddleware is next, so 500s still pass through CORS
    # and request context.
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_request_bytes)
    app.add_middleware(UnhandledErrorMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,  # needed for the httpOnly refresh cookie
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(RequestContextMiddleware)

    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(auth_router, prefix=API_PREFIX)
    app.include_router(users_router, prefix=API_PREFIX)
    app.include_router(tags_router, prefix=API_PREFIX)
    app.include_router(hospitals_router, prefix=API_PREFIX)
    app.include_router(registrations_router, prefix=API_PREFIX)
    app.include_router(visits_router, prefix=API_PREFIX)
    app.include_router(consoles_router, prefix=API_PREFIX)
    app.include_router(alerts_router, prefix=API_PREFIX)
    app.include_router(assets_router, prefix=API_PREFIX)
    app.include_router(stats_router, prefix=API_PREFIX)
    app.include_router(exports_router, prefix=API_PREFIX)
    app.include_router(settings_router, prefix=API_PREFIX)
    app.include_router(uploads_router, prefix=API_PREFIX)
    return app
