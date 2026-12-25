"""Domain exceptions for Solia billing rules."""


class DomainError(Exception):
    """Base exception for all billing domain errors."""


class DomainValidationError(DomainError):
    """Raised when domain input invariants are violated."""


class InvalidStateTransitionError(DomainError):
    """Raised when a receipt attempts an illegal lifecycle state transition."""


class PdfGenerationNotAllowedError(DomainError):
    """Raised when PDF generation is attempted before SUNAT CDR acceptance."""
