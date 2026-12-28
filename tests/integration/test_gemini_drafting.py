"""Optional live integration test for Gemini HITL structured receipt drafting."""

from decimal import Decimal

import pytest

from solia.domain import DocumentType, build_draft_preview
from solia.infrastructure.ai import GeminiAiDrafter
from solia.infrastructure.config import load_settings


@pytest.mark.integration
def test_live_gemini_extracts_peruvian_furniture_boleta_and_computes_exact_totals() -> None:
    """Run one live Gemini Structured Output draft when GEMINI_API_KEY is configured."""
    settings = load_settings()
    if not settings.gemini_api_key:
        pytest.skip("Skipping live Gemini drafting test: GEMINI_API_KEY is not set in .env.")

    drafter = GeminiAiDrafter(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
    )
    prompt = (
        "boleta para DNI 45678912 por 1 cómoda de melamina 1.20 con espejo a 360 "
        "y 2 sillas de metal a 55"
    )
    intent = drafter.extract_draft(prompt, catalog=[])
    preview = build_draft_preview(intent, suggested_series="B001")

    print(f"\n[Gemini {settings.gemini_model}] Intent: {intent}")
    print(f"[Gemini {settings.gemini_model}] Totals: {preview.totals}")

    assert intent.document_type == DocumentType.BOLETA
    assert intent.customer_id_number == "45678912"
    assert len(intent.items) == 2
    assert preview.totals is not None
    assert preview.totals.payable_total == Decimal("470.00")
