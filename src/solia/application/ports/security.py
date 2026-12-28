"""Hexagonal port for encrypting and decrypting tenant secrets at rest."""

from typing import Protocol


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
