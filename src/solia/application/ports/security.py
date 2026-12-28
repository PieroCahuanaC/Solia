"""Hexagonal ports for tenant secret encryption and expiring PDF share tokens."""

from typing import Protocol
from uuid import UUID

from solia.application.ports.pdf import PdfFormat


class SecretCipherPort(Protocol):
    """Port for symmetric authenticated encryption of tenant credentials and certificates."""

    def encrypt_text(self, plaintext: str) -> str:
        """Encrypt a UTF-8 string secret into an ASCII ciphertext token."""
        ...

    def decrypt_text(self, ciphertext: str) -> str:
        """Decrypt an ASCII ciphertext token back into its original UTF-8 string."""
        ...

    def encrypt_bytes(self, plaintext: bytes) -> bytes:
        """Encrypt raw binary secret material (e.g., .pfx bundle) into ciphertext bytes."""
        ...

    def decrypt_bytes(self, ciphertext: bytes) -> bytes:
        """Decrypt ciphertext bytes back into the original binary payload."""
        ...


class ShareTokenPort(Protocol):
    """Port for generating and verifying signed expiring public PDF share tokens."""

    def create_token(self, receipt_id: UUID, pdf_format: PdfFormat, ttl_seconds: int) -> str:
        """Create a signed URL-safe token encoding receipt_id, format, and expiration."""
        ...

    def verify_token(self, token: str) -> tuple[UUID, PdfFormat]:
        """Verify token signature and expiration, returning (receipt_id, pdf_format)."""
        ...
