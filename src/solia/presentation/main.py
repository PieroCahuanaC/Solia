"""FastAPI application factory and module-level ASGI entrypoint for Solia."""

import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from solia.infrastructure.config import AppSettings, load_settings, validate_production_settings
from solia.infrastructure.logging import configure_logging, log_http_request
from solia.presentation.dependencies import AppContainer
from solia.presentation.error_handlers import register_exception_handlers
from solia.presentation.rate_limit import SlidingWindowRateLimiter
from solia.presentation.routers import (
    assistant_router,
    companies_router,
    health_router,
    products_router,
    public_router,
    receipts_router,
)


def create_app(
    container: AppContainer | None = None,
    settings: AppSettings | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
) -> FastAPI:
    """Create and configure the Solia FastAPI application."""
    effective_settings = (
        container.settings if container is not None else (settings or load_settings())
    )
    validate_production_settings(effective_settings)
    configure_logging()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if getattr(application.state, "owns_container", False):
                active_container: AppContainer | None = getattr(
                    application.state, "container", None
                )
                if active_container is not None:
                    active_container.close()

    application = FastAPI(
        title="Solia API",
        version="0.4.0",
        description=(
            "Multi-RUC electronic invoicing REST API for Peru / SUNAT "
            "(SEE del Contribuyente) built with Hexagonal Architecture."
        ),
        lifespan=lifespan,
    )

    application.state.settings = effective_settings
    application.state.container = container
    application.state.owns_container = False
    application.state.rate_limiter = rate_limiter or SlidingWindowRateLimiter()

    @application.middleware("http")
    async def structured_request_logging_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("x-request-id") or uuid4().hex[:12]
        started = time.monotonic()
        response = await call_next(request)
        duration_ms = (time.monotonic() - started) * 1000.0
        response.headers["X-Request-ID"] = request_id
        log_http_request(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
        )
        return response

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(effective_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "X-Request-ID", "Retry-After"],
    )

    register_exception_handlers(application)

    application.include_router(health_router)
    application.include_router(companies_router)
    application.include_router(products_router)
    application.include_router(receipts_router)
    application.include_router(assistant_router)
    application.include_router(public_router)

    return application


app = create_app()
