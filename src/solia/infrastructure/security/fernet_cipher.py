"""Fernet symmetric authenticated cipher adapter implementing SecretCipherPort."""

from cryptography.fernet import Fernet, InvalidToken


def generate_master_key() -> str:
    """Generate a new URL-safe base64-encoded 32-byte Fernet master key."""
    return Fernet.generate_key().decode("ascii")


class FernetSecretCipher:
    """Encrypt and decrypt tenant credentials and .pfx bundles via Fernet."""

    def __init__(self, master_key: str | bytes) -> None:
        key_bytes = master_key.encode("ascii") if isinstance(master_key, str) else master_key
        if not key_bytes.strip():
            raise ValueError("SOLIA_MASTER_KEY must be a non-empty valid Fernet key.")
        self._fernet = Fernet(key_bytes)

    def encrypt_text(self, plaintext: str) -> str:
        """Encrypt a UTF-8 string secret into an ASCII Fernet token."""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt_text(self, ciphertext: str) -> str:
        """Decrypt an ASCII Fernet token back into its original UTF-8 string."""
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError(
                "Failed to decrypt secret text: invalid key or corrupted token."
            ) from exc

    def encrypt_bytes(self, plaintext: bytes) -> bytes:
        """Encrypt binary secret bytes (such as a .pfx bundle)."""
        return self._fernet.encrypt(plaintext)

    def decrypt_bytes(self, ciphertext: bytes) -> bytes:
        """Decrypt Fernet-encrypted binary bytes back into the original payload."""
        try:
            return self._fernet.decrypt(ciphertext)
        except InvalidToken as exc:
            raise ValueError(
                "Failed to decrypt secret bytes: invalid key or corrupted token."
            ) from exc
