"""FastAPI application factory and module-level ASGI entrypoint for Solia."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from solia.infrastructure.config import AppSettings, load_settings
from solia.presentation.dependencies import AppContainer
from solia.presentation.error_handlers import register_exception_handlers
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
) -> FastAPI:
    """Create and configure the Solia FastAPI application."""
    effective_settings = (
        container.settings if container is not None else (settings or load_settings())
    )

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
        version="0.2.0",
        description=(
            "Multi-RUC electronic invoicing REST API for Peru / SUNAT "
            "(SEE del Contribuyente) built with Hexagonal Architecture."
        ),
        lifespan=lifespan,
    )

    application.state.settings = effective_settings
    application.state.container = container
    application.state.owns_container = False

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(effective_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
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
