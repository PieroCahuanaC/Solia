"""Domain exceptions for Solia billing rules."""


class DomainError(Exception):
    """Base exception for all billing domain errors."""


class DomainValidationError(DomainError):
    """Raised when domain input invariants are violated."""


class InvalidStateTransitionError(DomainError):
    """Raised when a receipt attempts an illegal lifecycle state transition."""


class PdfGenerationNotAllowedError(DomainError):
    """Raised when PDF generation is attempted before SUNAT CDR acceptance."""


class ReceiptAlreadyVoidedError(DomainError):
    """Raised when attempting to void a receipt that already has an accepted Credit Note."""


class DuplicateResourceError(DomainError):
    """Raised when attempting to create a duplicate unique domain entity."""


class ResourceNotFoundError(DomainError):
    """Raised when a requested domain entity cannot be found."""


class InvalidShareTokenError(DomainError):
    """Raised when a signed PDF share token is malformed, tampered, or expired."""
