"""FastAPI application factory.

`create_app()` builds a fully configured app with no import-time side effects.
`app` is created lazily for `uvicorn forge.main:app`.
"""

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from forge.api.v1 import (
    auth,
    clarify,
    evidence,
    health,
    inputs,
    projects,
    providers,
    runs,
    search,
    sources,
)
from forge.core.config import Settings, get_settings
from forge.core.errors import register_error_handlers
from forge.core.logging import configure_logging, get_logger
from forge.core.middleware import (
    BodySizeLimitMiddleware,
    CatchAllErrorsMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from forge.db.session import create_engine, create_session_factory
from forge.gateway.providers import make_adapters
from forge.intake.inputs import UPLOAD_BODY_MAX_BYTES
from forge.retrieval.tiers import load_tiers

API_PREFIX = "/api/v1"
UPLOAD_PATH = re.compile(rf"{API_PREFIX}/runs/[0-9a-fA-F-]{{36}}/inputs/files")
DOCS_PATHS = frozenset({"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"})


def build_router() -> APIRouter:
    router = APIRouter(prefix=API_PREFIX)
    router.include_router(health.router)
    router.include_router(auth.router)
    router.include_router(projects.router)
    router.include_router(runs.router)
    router.include_router(inputs.router)
    router.include_router(clarify.router)
    router.include_router(providers.router)
    router.include_router(search.router)
    router.include_router(sources.router)
    router.include_router(evidence.router)
    return router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_logs=settings.app_env != "local")
    log = get_logger("forge.app")
    tiers = load_tiers(settings.source_tiers_file)  # invalid file → start-up stops (AC-P4.2)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = create_engine(settings)
        app.state.session_factory = create_session_factory(app.state.engine)
        app.state.tiers = tiers
        log.info("startup", env=settings.app_env.value, version=settings.app_version)
        try:
            yield
        finally:
            await app.state.engine.dispose()
            log.info("shutdown")

    app = FastAPI(
        title="FORGE API",
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.state.settings = settings
    app.state.llm_adapters = make_adapters(settings)  # tests replace these with fakes

    register_error_handlers(app)
    app.include_router(build_router())

    # Middleware runs outermost-last-added: request context wraps everything,
    # the catch-all error handler sits innermost so its responses get all headers.
    app.add_middleware(CatchAllErrorsMiddleware)
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=settings.max_request_body_bytes,
        overrides=((UPLOAD_PATH, UPLOAD_BODY_MAX_BYTES),),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID", "X-CSRF-Token"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)
    app.add_middleware(
        SecurityHeadersMiddleware, hsts=settings.is_production_like, docs_paths=DOCS_PATHS
    )
    app.add_middleware(RequestContextMiddleware)
    return app


def __getattr__(name: str) -> FastAPI:
    """Create `app` on first access, so importing this module has no side effects."""
    if name == "app":
        application = create_app()
        globals()["app"] = application
        return application
    raise AttributeError(name)
