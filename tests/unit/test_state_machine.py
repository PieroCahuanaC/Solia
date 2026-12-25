"""Unit tests for the receipt lifecycle state machine and No-CDR, No-PDF gate."""

import pytest

from solia.domain import (
    ALLOWED_TRANSITIONS,
    InvalidStateTransitionError,
    PdfGenerationNotAllowedError,
    ReceiptStatus,
    can_generate_pdf,
    ensure_pdf_generation_allowed,
    transition_status,
)


class TestReceiptStateMachine:
    """Verify every valid and illegal state transition."""

    @pytest.mark.parametrize(
        ("current", "target"),
        [
            (ReceiptStatus.DRAFT, ReceiptStatus.SIGNING),
            (ReceiptStatus.SIGNING, ReceiptStatus.SENDING),
            (ReceiptStatus.SIGNING, ReceiptStatus.DRAFT),
            (ReceiptStatus.SENDING, ReceiptStatus.ACCEPTED),
            (ReceiptStatus.SENDING, ReceiptStatus.REJECTED),
            (ReceiptStatus.SENDING, ReceiptStatus.PENDING_VERIFICATION),
            (ReceiptStatus.PENDING_VERIFICATION, ReceiptStatus.ACCEPTED),
            (ReceiptStatus.PENDING_VERIFICATION, ReceiptStatus.REJECTED),
        ],
    )
    def test_allowed_transitions_succeed(
        self,
        current: ReceiptStatus,
        target: ReceiptStatus,
    ) -> None:
        assert transition_status(current, target) == target

    @pytest.mark.parametrize(
        ("current", "target"),
        [
            (ReceiptStatus.DRAFT, ReceiptStatus.SENDING),
            (ReceiptStatus.DRAFT, ReceiptStatus.ACCEPTED),
            (ReceiptStatus.DRAFT, ReceiptStatus.REJECTED),
            (ReceiptStatus.SIGNING, ReceiptStatus.ACCEPTED),
            (ReceiptStatus.SENDING, ReceiptStatus.DRAFT),
            (ReceiptStatus.PENDING_VERIFICATION, ReceiptStatus.SENDING),
            (ReceiptStatus.ACCEPTED, ReceiptStatus.REJECTED),
            (ReceiptStatus.ACCEPTED, ReceiptStatus.DRAFT),
            (ReceiptStatus.REJECTED, ReceiptStatus.ACCEPTED),
            (ReceiptStatus.REJECTED, ReceiptStatus.DRAFT),
        ],
    )
    def test_illegal_transitions_raise_error(
        self,
        current: ReceiptStatus,
        target: ReceiptStatus,
    ) -> None:
        with pytest.raises(InvalidStateTransitionError, match="Illegal receipt state transition"):
            transition_status(current, target)

    def test_terminal_states_have_no_outgoing_transitions(self) -> None:
        assert ALLOWED_TRANSITIONS[ReceiptStatus.ACCEPTED] == frozenset()
        assert ALLOWED_TRANSITIONS[ReceiptStatus.REJECTED] == frozenset()


class TestNoCdrNoPdfGate:
    """Verify PDF release is strictly locked unless receipt is ACCEPTED."""

    def test_can_generate_pdf_only_when_accepted(self) -> None:
        for status in ReceiptStatus:
            if status == ReceiptStatus.ACCEPTED:
                assert can_generate_pdf(status) is True
                ensure_pdf_generation_allowed(status)
            else:
                assert can_generate_pdf(status) is False
                with pytest.raises(PdfGenerationNotAllowedError):
                    ensure_pdf_generation_allowed(status)
