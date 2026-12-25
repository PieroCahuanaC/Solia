"""Explicit receipt lifecycle state machine and No-CDR, No-PDF compliance gate."""

from enum import StrEnum

from solia.domain.exceptions import InvalidStateTransitionError, PdfGenerationNotAllowedError


class ReceiptStatus(StrEnum):
    """Lifecycle states of an electronic receipt."""

    DRAFT = "DRAFT"
    SIGNING = "SIGNING"
    SENDING = "SENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    PENDING_VERIFICATION = "PENDING_VERIFICATION"


ALLOWED_TRANSITIONS: dict[ReceiptStatus, frozenset[ReceiptStatus]] = {
    ReceiptStatus.DRAFT: frozenset({ReceiptStatus.SIGNING}),
    ReceiptStatus.SIGNING: frozenset({ReceiptStatus.SENDING, ReceiptStatus.DRAFT}),
    ReceiptStatus.SENDING: frozenset(
        {
            ReceiptStatus.ACCEPTED,
            ReceiptStatus.REJECTED,
            ReceiptStatus.PENDING_VERIFICATION,
        }
    ),
    ReceiptStatus.PENDING_VERIFICATION: frozenset(
        {
            ReceiptStatus.ACCEPTED,
            ReceiptStatus.REJECTED,
        }
    ),
    ReceiptStatus.ACCEPTED: frozenset(),
    ReceiptStatus.REJECTED: frozenset(),
}


def transition_status(current: ReceiptStatus, target: ReceiptStatus) -> ReceiptStatus:
    """Validate and return the target receipt status.

    Raises:
        InvalidStateTransitionError: If transitioning from ``current`` to ``target`` is not allowed.
    """
    allowed = ALLOWED_TRANSITIONS[current]
    if target not in allowed:
        raise InvalidStateTransitionError(
            f"Illegal receipt state transition: {current.value} -> {target.value}."
        )
    return target


def can_generate_pdf(status: ReceiptStatus) -> bool:
    """Return True strictly when the receipt has an accepted SUNAT CDR (No-CDR, No-PDF gate)."""
    return status == ReceiptStatus.ACCEPTED


def ensure_pdf_generation_allowed(status: ReceiptStatus) -> None:
    """Enforce the No-CDR, No-PDF compliance gate before generating or sharing PDFs."""
    if not can_generate_pdf(status):
        raise PdfGenerationNotAllowedError(
            f"PDF generation is blocked while receipt status is {status.value}; "
            "an accepted SUNAT CDR is required."
        )
