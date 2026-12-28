"""HMAC-SHA256 signed expiring share tokens and 1-tap Peruvian wa.me deep links."""

import base64
import hashlib
import hmac
import json
import time
from urllib.parse import quote
from uuid import UUID

from solia.application.ports.pdf import PdfFormat
from solia.domain.exceptions import DomainValidationError, InvalidShareTokenError


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def build_whatsapp_share_url(
    phone: str,
    document_number: str,
    share_url: str,
) -> str:
    """Build a 1-tap Peruvian WhatsApp (wa.me) deep link carrying a signed PDF URL."""
    digits = phone.strip().replace(" ", "").replace("-", "")
    if len(digits) != 9 or not digits.isascii() or not digits.isdigit():
        raise DomainValidationError("whatsapp_phone must be a 9-digit Peruvian mobile number.")

    message = f"Hola, adjunto tu comprobante electrónico {document_number}: {share_url}"
    encoded_text = quote(message, safe="")
    return f"https://wa.me/51{digits}?text={encoded_text}"


class HmacShareTokenService:
    """Stateless HMAC-SHA256 expiring token service derived from SOLIA_MASTER_KEY."""

    def __init__(self, master_key: str | bytes) -> None:
        key_bytes = master_key.encode("utf-8") if isinstance(master_key, str) else master_key
        if not key_bytes.strip():
            raise ValueError("SOLIA_MASTER_KEY must be non-empty to derive share token key.")
        self._signing_key = hmac.new(
            key_bytes,
            b"solia-pdf-share-token-v1",
            hashlib.sha256,
        ).digest()

    def create_token(self, receipt_id: UUID, pdf_format: PdfFormat, ttl_seconds: int) -> str:
        """Create a URL-safe HMAC-SHA256 signed token expiring in ``ttl_seconds``."""
        if ttl_seconds <= 0:
            raise DomainValidationError("ttl_seconds must be strictly greater than zero.")

        payload_obj = {
            "rid": str(receipt_id),
            "fmt": pdf_format.value,
            "exp": int(time.time()) + ttl_seconds,
        }
        payload_bytes = json.dumps(payload_obj, separators=(",", ":"), sort_keys=True).encode(
            "utf-8"
        )
        payload_b64 = _b64url_encode(payload_bytes)
        sig_bytes = hmac.new(
            self._signing_key,
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        sig_b64 = _b64url_encode(sig_bytes)
        return f"{payload_b64}.{sig_b64}"

    def verify_token(self, token: str) -> tuple[UUID, PdfFormat]:
        """Verify HMAC signature and expiration; return ``(receipt_id, pdf_format)``."""
        if not token or "." not in token:
            raise InvalidShareTokenError("Malformed share token.")

        parts = token.split(".")
        if len(parts) != 2:
            raise InvalidShareTokenError("Malformed share token.")

        payload_b64, sig_b64 = parts
        expected_sig = _b64url_encode(
            hmac.new(
                self._signing_key,
                payload_b64.encode("ascii"),
                hashlib.sha256,
            ).digest()
        )
        if not hmac.compare_digest(sig_b64, expected_sig):
            raise InvalidShareTokenError("Invalid share token signature.")

        try:
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
            exp = int(payload["exp"])
            receipt_id = UUID(str(payload["rid"]))
            pdf_format = PdfFormat(str(payload["fmt"]))
        except (ValueError, KeyError, TypeError) as exc:
            raise InvalidShareTokenError("Invalid share token payload.") from exc

        if int(time.time()) > exp:
            raise InvalidShareTokenError("Share token has expired.")

        return receipt_id, pdf_format
