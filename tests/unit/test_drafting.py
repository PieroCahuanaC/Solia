"""Unit tests for pure-Python HITL AI receipt drafting models and readiness rules."""

from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from solia.domain import (
    AiExtractedIntent,
    CustomerIdType,
    DocumentType,
    DomainValidationError,
    DraftedCustomer,
    DraftedLineItem,
    build_draft_preview,
)


class TestDraftedLineItemValidation:
    """Verify strict Decimal and non-empty invariants on AI-extracted line items."""

    def test_valid_line_item_succeeds(self) -> None:
        item = DraftedLineItem(
            description="Cómoda de melamina",
            quantity=Decimal("1"),
            unit_price=Decimal("360.00"),
            igv_included=True,
            matched_product_id=uuid4(),
        )
        assert item.quantity == Decimal("1")
        assert item.unit_price == Decimal("360.00")

    def test_rejects_empty_description_and_bad_decimals(self) -> None:
        with pytest.raises(DomainValidationError, match="description"):
            DraftedLineItem(description="  ", quantity=Decimal("1"), unit_price=Decimal("10.00"))

        bad_float: Any = 360.0
        with pytest.raises(DomainValidationError, match="float"):
            DraftedLineItem(description="Cómoda", quantity=Decimal("1"), unit_price=bad_float)

        bad_int: Any = 2
        with pytest.raises(DomainValidationError, match="Decimal"):
            DraftedLineItem(description="Cómoda", quantity=bad_int, unit_price=Decimal("10.00"))

        with pytest.raises(DomainValidationError, match="finite"):
            DraftedLineItem(
                description="Cómoda",
                quantity=Decimal("1"),
                unit_price=Decimal("NaN"),
            )

        with pytest.raises(DomainValidationError, match="greater than zero"):
            DraftedLineItem(
                description="Cómoda",
                quantity=Decimal("0"),
                unit_price=Decimal("10.00"),
            )


class TestAiExtractedIntentAndBuildDraftPreview:
    """Verify deterministic totals and SUNAT readiness rules across Boleta and Factura."""

    def test_rejects_credit_note_document_type(self) -> None:
        with pytest.raises(DomainValidationError, match="only supports FACTURA"):
            AiExtractedIntent(document_type=DocumentType.CREDIT_NOTE)

    def test_boleta_below_700_defaults_to_anonymous_and_is_ready(self) -> None:
        intent = AiExtractedIntent(
            document_type=DocumentType.BOLETA,
            items=(
                DraftedLineItem("Cómoda 1.20m", Decimal("1"), Decimal("360.00")),
                DraftedLineItem("Silla de metal", Decimal("2"), Decimal("55.00")),
            ),
        )

        preview = build_draft_preview(intent, suggested_series="B001")

        assert preview.ready_to_emit is True
        assert preview.missing_fields == ()
        assert preview.customer.id_type == CustomerIdType.NONE
        assert preview.customer.id_number == "-"
        assert preview.customer.legal_name == "CLIENTE VARIOS"
        assert preview.customer.lookup_source == "anonymous"
        assert preview.totals is not None
        assert preview.totals.payable_total == Decimal("470.00")
        assert preview.totals.op_gravada == Decimal("398.30")
        assert preview.totals.total_igv == Decimal("71.70")

    def test_boleta_below_700_with_dni_missing_name_flags_customer_legal_name(self) -> None:
        intent = AiExtractedIntent(
            document_type=DocumentType.BOLETA,
            customer_id_type=CustomerIdType.DNI,
            customer_id_number="45678912",
            customer_name=None,
            items=(DraftedLineItem("Silla", Decimal("1"), Decimal("100.00")),),
        )

        preview = build_draft_preview(intent, suggested_series="B001")

        assert preview.ready_to_emit is False
        assert preview.missing_fields == ("customer_legal_name",)
        assert preview.customer.id_number == "45678912"
        assert preview.customer.lookup_source == "manual_required"

    def test_boleta_at_or_above_700_requires_dni_and_legal_name(self) -> None:
        intent = AiExtractedIntent(
            document_type=DocumentType.BOLETA,
            items=(DraftedLineItem("Juego de comedor", Decimal("1"), Decimal("700.00")),),
        )

        preview = build_draft_preview(intent, suggested_series="B001")

        assert preview.ready_to_emit is False
        assert "customer_dni" in preview.missing_fields
        assert "customer_legal_name" in preview.missing_fields
        assert preview.customer.id_type == CustomerIdType.DNI
        assert preview.customer.lookup_source == "manual_required"

    def test_boleta_above_700_with_resolved_dni_is_ready(self) -> None:
        intent = AiExtractedIntent(
            document_type=DocumentType.BOLETA,
            items=(DraftedLineItem("Ropero", Decimal("1"), Decimal("850.00")),),
        )
        resolved = DraftedCustomer(
            id_type=CustomerIdType.DNI,
            id_number="45678912",
            legal_name="JUAN PÉREZ GARCÍA",
            lookup_source="local_cache",
        )

        preview = build_draft_preview(intent, suggested_series="B001", resolved_customer=resolved)

        assert preview.ready_to_emit is True
        assert preview.missing_fields == ()
        assert preview.customer.lookup_source == "local_cache"

    def test_factura_requires_valid_11_digit_ruc_and_legal_name(self) -> None:
        intent = AiExtractedIntent(
            document_type=DocumentType.FACTURA,
            items=(DraftedLineItem("Escritorio", Decimal("10"), Decimal("150.00")),),
        )

        preview = build_draft_preview(intent, suggested_series="F001")

        assert preview.ready_to_emit is False
        assert preview.missing_fields == ("customer_ruc", "customer_legal_name")
        assert preview.totals is not None
        assert preview.totals.payable_total == Decimal("1500.00")

    def test_empty_items_and_needs_clarification_block_readiness(self) -> None:
        intent = AiExtractedIntent(
            document_type=DocumentType.BOLETA,
            items=(),
            needs_clarification=True,
            clarification_question="¿Cuál es el precio unitario de la mesa?",
        )

        preview = build_draft_preview(intent, suggested_series="B001")

        assert preview.ready_to_emit is False
        assert preview.totals is None
        assert "items" in preview.missing_fields
        assert preview.needs_clarification is True
        assert preview.clarification_question == "¿Cuál es el precio unitario de la mesa?"
