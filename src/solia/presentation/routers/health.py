"""Unauthenticated health check router."""

from fastapi import APIRouter

from solia.presentation.schemas import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Return service liveness indicator."""
    return HealthResponse(status="ok", service="solia")
