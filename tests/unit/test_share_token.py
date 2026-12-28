"""Unit tests for HMAC-SHA256 expiring share tokens and Peruvian wa.me links."""

import time
from uuid import uuid4

import pytest

from solia.application.ports.pdf import PdfFormat
from solia.domain import DomainValidationError, InvalidShareTokenError
from solia.infrastructure.security import (
    HmacShareTokenService,
    build_whatsapp_share_url,
    generate_master_key,
)


class TestHmacShareTokenService:
    """Verify round-trip signing, expiration, and tamper rejection."""

    @pytest.mark.parametrize("pdf_format", [PdfFormat.TICKET_80MM, PdfFormat.A4])
    def test_create_and_verify_token_round_trip(self, pdf_format: PdfFormat) -> None:
        service = HmacShareTokenService(generate_master_key())
        receipt_id = uuid4()

        token = service.create_token(receipt_id, pdf_format, ttl_seconds=3600)
        parsed_id, parsed_format = service.verify_token(token)

        assert parsed_id == receipt_id
        assert parsed_format == pdf_format

    def test_expired_token_is_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        service = HmacShareTokenService(generate_master_key())
        receipt_id = uuid4()

        monkeypatch.setattr(time, "time", lambda: 1_700_000_000.0)
        token = service.create_token(receipt_id, PdfFormat.TICKET_80MM, ttl_seconds=60)

        monkeypatch.setattr(time, "time", lambda: 1_700_000_061.0)
        with pytest.raises(InvalidShareTokenError, match="expired"):
            service.verify_token(token)

    def test_tampered_token_and_wrong_key_are_rejected(self) -> None:
        service_a = HmacShareTokenService(generate_master_key())
        service_b = HmacShareTokenService(generate_master_key())
        token = service_a.create_token(uuid4(), PdfFormat.A4, ttl_seconds=3600)

        payload_part, sig_part = token.split(".")
        tampered_sig = f"{payload_part}.{'A' * len(sig_part)}"

        with pytest.raises(InvalidShareTokenError, match="signature"):
            service_a.verify_token(tampered_sig)
        with pytest.raises(InvalidShareTokenError, match="signature"):
            service_b.verify_token(token)
        with pytest.raises(InvalidShareTokenError, match="Malformed"):
            service_a.verify_token("not-a-valid-token")

    def test_non_positive_ttl_raises_validation_error(self) -> None:
        service = HmacShareTokenService(generate_master_key())
        with pytest.raises(DomainValidationError, match="ttl_seconds"):
            service.create_token(uuid4(), PdfFormat.TICKET_80MM, ttl_seconds=0)


class TestWhatsappDeepLink:
    """Verify Peruvian 9-digit phone formatting and URL encoding."""

    def test_builds_peruvian_wa_me_url(self) -> None:
        url = build_whatsapp_share_url(
            phone="987 654-321",
            document_number="B001-12",
            share_url="https://api.solia.pe/api/v1/public/receipts/tok123/pdf",
        )

        assert url.startswith("https://wa.me/51987654321?text=")
        assert "B001-12" in url
        assert "https%3A%2F%2Fapi.solia.pe%2Fapi%2Fv1%2Fpublic%2Freceipts%2Ftok123%2Fpdf" in url

    @pytest.mark.parametrize("bad_phone", ["12345", "51987654321", "98765432A", ""])
    def test_invalid_phone_raises_validation_error(self, bad_phone: str) -> None:
        with pytest.raises(DomainValidationError, match="whatsapp_phone"):
            build_whatsapp_share_url(bad_phone, "B001-1", "https://example.com/p.pdf")
