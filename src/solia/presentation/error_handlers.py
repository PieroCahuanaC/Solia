"""FastAPI exception handlers mapping pure domain errors to consistent HTTP status codes."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from solia.domain.exceptions import (
    DomainValidationError,
    DuplicateResourceError,
    InvalidShareTokenError,
    InvalidStateTransitionError,
    PdfGenerationNotAllowedError,
    ReceiptAlreadyVoidedError,
    ResourceNotFoundError,
)
from solia.presentation.rate_limit import RateLimitExceededError


def _error_json(status_code: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"code": code, "detail": detail},
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register domain-to-HTTP exception mappings on the FastAPI application."""

    @app.exception_handler(DomainValidationError)
    async def handle_validation_error(
        request: Request,
        exc: DomainValidationError,
    ) -> JSONResponse:
        del request
        return _error_json(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "DOMAIN_VALIDATION_ERROR",
            str(exc),
        )

    @app.exception_handler(ResourceNotFoundError)
    async def handle_not_found(
        request: Request,
        exc: ResourceNotFoundError,
    ) -> JSONResponse:
        del request
        return _error_json(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", str(exc))

    @app.exception_handler(DuplicateResourceError)
    async def handle_duplicate(
        request: Request,
        exc: DuplicateResourceError,
    ) -> JSONResponse:
        del request
        return _error_json(status.HTTP_409_CONFLICT, "DUPLICATE_RESOURCE", str(exc))

    @app.exception_handler(ReceiptAlreadyVoidedError)
    async def handle_already_voided(
        request: Request,
        exc: ReceiptAlreadyVoidedError,
    ) -> JSONResponse:
        del request
        return _error_json(status.HTTP_409_CONFLICT, "RECEIPT_ALREADY_VOIDED", str(exc))

    @app.exception_handler(InvalidStateTransitionError)
    async def handle_invalid_transition(
        request: Request,
        exc: InvalidStateTransitionError,
    ) -> JSONResponse:
        del request
        return _error_json(status.HTTP_409_CONFLICT, "INVALID_STATE_TRANSITION", str(exc))

    @app.exception_handler(PdfGenerationNotAllowedError)
    async def handle_pdf_blocked(
        request: Request,
        exc: PdfGenerationNotAllowedError,
    ) -> JSONResponse:
        del request
        return _error_json(status.HTTP_409_CONFLICT, "PDF_GENERATION_NOT_ALLOWED", str(exc))

    @app.exception_handler(InvalidShareTokenError)
    async def handle_invalid_share_token(
        request: Request,
        exc: InvalidShareTokenError,
    ) -> JSONResponse:
        del request
        return _error_json(status.HTTP_401_UNAUTHORIZED, "INVALID_SHARE_TOKEN", str(exc))

    @app.exception_handler(RateLimitExceededError)
    async def handle_rate_limit_exceeded(
        request: Request,
        exc: RateLimitExceededError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"code": "RATE_LIMIT_EXCEEDED", "detail": exc.detail},
            headers={"Retry-After": str(exc.retry_after)},
        )
