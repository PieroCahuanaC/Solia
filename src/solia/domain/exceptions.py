"""Domain exceptions for Solia billing rules."""


class DomainError(Exception):
    """Base exception for all billing domain errors."""


class DomainValidationError(DomainError):
    """Raised when domain input invariants are violated."""
