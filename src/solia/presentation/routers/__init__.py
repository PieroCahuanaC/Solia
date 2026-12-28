"""FastAPI route modules for the Solia REST API."""

from solia.presentation.routers.assistant import router as assistant_router
from solia.presentation.routers.companies import router as companies_router
from solia.presentation.routers.health import router as health_router
from solia.presentation.routers.products import router as products_router
from solia.presentation.routers.public import router as public_router
from solia.presentation.routers.receipts import router as receipts_router

__all__ = [
    "assistant_router",
    "companies_router",
    "health_router",
    "products_router",
    "public_router",
    "receipts_router",
]
