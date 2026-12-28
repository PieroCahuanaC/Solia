"""Unit tests for Supabase Auth JWT verification (ES256, RS256, HS256, and 401 errors)."""

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from solia.presentation.auth import (
    AuthenticatedUser,
    InvalidJwtError,
    SupabaseJwtVerifier,
    get_current_user,
    get_jwt_verifier,
)


def _claims(exp_offset: int = 3600) -> dict[str, object]:
    now = int(time.time())
    return {
        "sub": "user-uuid-123",
        "email": "seller@solia.pe",
        "role": "authenticated",
        "aud": "authenticated",
        "iat": now,
        "exp": now + exp_offset,
    }


class TestSupabaseJwtVerifier:
    """Verify ES256/RS256 JWKS verification, HS256 fallback, and failure modes."""

    def test_verifies_valid_es256_token_via_jwks(self) -> None:
        private_key = ec.generate_private_key(ec.SECP256R1())
        public_key = private_key.public_key()
        token = jwt.encode(_claims(), private_key, algorithm="ES256", headers={"kid": "k1"})

        fake_jwks = MagicMock()
        fake_jwks.get_signing_key_from_jwt.return_value = SimpleNamespace(key=public_key)
        verifier = SupabaseJwtVerifier(jwks_client=fake_jwks)

        user = verifier.verify_token(token)

        assert user == AuthenticatedUser(
            user_id="user-uuid-123",
            email="seller@solia.pe",
            role="authenticated",
        )

    def test_verifies_valid_rs256_token_via_jwks(self) -> None:
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()
        token = jwt.encode(_claims(), private_key, algorithm="RS256", headers={"kid": "k2"})

        fake_jwks = MagicMock()
        fake_jwks.get_signing_key_from_jwt.return_value = SimpleNamespace(key=public_key)
        verifier = SupabaseJwtVerifier(jwks_client=fake_jwks)

        user = verifier.verify_token(token)

        assert user.user_id == "user-uuid-123"
        assert user.email == "seller@solia.pe"

    def test_verifies_valid_hs256_fallback_token(self) -> None:
        secret = "test-supabase-hs256-jwt-secret-32bytes!!"
        token = jwt.encode(_claims(), secret, algorithm="HS256")
        verifier = SupabaseJwtVerifier(jwt_secret=secret)

        user = verifier.verify_token(token)

        assert user.user_id == "user-uuid-123"
        assert user.role == "authenticated"

    def test_rejects_expired_token(self) -> None:
        secret = "test-supabase-hs256-jwt-secret-32bytes!!"
        expired_token = jwt.encode(_claims(exp_offset=-60), secret, algorithm="HS256")
        verifier = SupabaseJwtVerifier(jwt_secret=secret)

        with pytest.raises(InvalidJwtError, match="expired"):
            verifier.verify_token(expired_token)

    def test_rejects_invalid_signature(self) -> None:
        token = jwt.encode(_claims(), "wrong-secret-01234567890123456789012345", algorithm="HS256")
        verifier = SupabaseJwtVerifier(jwt_secret="right-secret-01234567890123456789012345")

        with pytest.raises(InvalidJwtError, match="Invalid or expired JWT"):
            verifier.verify_token(token)

    def test_rejects_malformed_and_missing_sub_tokens(self) -> None:
        secret = "test-supabase-hs256-jwt-secret-32bytes!!"
        verifier = SupabaseJwtVerifier(jwt_secret=secret)

        with pytest.raises(InvalidJwtError, match="Malformed"):
            verifier.verify_token("not.a.jwt")

        no_sub = jwt.encode(
            {"aud": "authenticated", "exp": int(time.time()) + 300},
            secret,
            algorithm="HS256",
        )
        with pytest.raises(InvalidJwtError, match="sub"):
            verifier.verify_token(no_sub)


def test_fastapi_dependency_returns_401_on_missing_or_bad_bearer_header() -> None:
    secret = "test-supabase-hs256-jwt-secret-32bytes!!"
    verifier = SupabaseJwtVerifier(jwt_secret=secret)

    mini_app = FastAPI()
    mini_app.dependency_overrides[get_jwt_verifier] = lambda: verifier

    @mini_app.get("/protected")
    def protected_route(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, str]:
        return {"user_id": user.user_id}

    client = TestClient(mini_app)

    assert client.get("/protected").status_code == 401
    assert (
        client.get("/protected", headers={"Authorization": "Bearer bad.token.here"}).status_code
        == 401
    )

    valid_token = jwt.encode(_claims(), secret, algorithm="HS256")
    resp = client.get("/protected", headers={"Authorization": f"Bearer {valid_token}"})
    assert resp.status_code == 200
    assert resp.json() == {"user_id": "user-uuid-123"}
