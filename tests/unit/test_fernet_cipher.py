"""Unit tests for FernetSecretCipher encryption at rest."""

import pytest

from solia.infrastructure.security import FernetSecretCipher, generate_master_key


class TestFernetSecretCipher:
    """Verify symmetric authenticated encryption round-trips and wrong-key rejection."""

    def test_text_encrypt_decrypt_round_trip(self) -> None:
        cipher = FernetSecretCipher(generate_master_key())
        plaintext = "SuperSecretSOLPassword!2026"

        ciphertext = cipher.encrypt_text(plaintext)

        assert ciphertext != plaintext
        assert cipher.decrypt_text(ciphertext) == plaintext

    def test_bytes_encrypt_decrypt_round_trip(self) -> None:
        cipher = FernetSecretCipher(generate_master_key())
        pfx_payload = b"\x30\x82\x0b\x01FAKE-PFX-BINARY-BYTES\x00\xff"

        encrypted = cipher.encrypt_bytes(pfx_payload)

        assert encrypted != pfx_payload
        assert cipher.decrypt_bytes(encrypted) == pfx_payload

    def test_wrong_key_rejects_decryption(self) -> None:
        cipher_a = FernetSecretCipher(generate_master_key())
        cipher_b = FernetSecretCipher(generate_master_key())

        encrypted_text = cipher_a.encrypt_text("sol-secret")
        encrypted_bytes = cipher_a.encrypt_bytes(b"pfx-secret")

        with pytest.raises(ValueError, match="Failed to decrypt secret text"):
            cipher_b.decrypt_text(encrypted_text)

        with pytest.raises(ValueError, match="Failed to decrypt secret bytes"):
            cipher_b.decrypt_bytes(encrypted_bytes)

    def test_empty_master_key_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="SOLIA_MASTER_KEY"):
            FernetSecretCipher("   ")
