"""Supabase Auth JWT verification (JWKS ES256/RS256 primary + optional HS256 fallback)."""

from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient, PyJWTError

_bearer_scheme = HTTPBearer(auto_error=False)
_ASYMMETRIC_ALGS = frozenset({"ES256", "RS256"})


class InvalidJwtError(Exception):
    """Raised when an incoming Supabase Auth JWT is invalid, expired, or unsupported."""


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified identity extracted from a Supabase Auth JWT."""

    user_id: str
    email: str | None = None
    role: str | None = None


class SupabaseJwtVerifier:
    """Verify Supabase Auth access tokens via JWKS (ES256/RS256) or HS256 secret fallback."""

    def __init__(
        self,
        supabase_url: str | None = None,
        jwt_secret: str | None = None,
        audience: str = "authenticated",
        jwks_client: PyJWKClient | None = None,
    ) -> None:
        self._jwt_secret = jwt_secret.strip() if jwt_secret and jwt_secret.strip() else None
        self._audience = audience
        if jwks_client is not None:
            self._jwks_client: PyJWKClient | None = jwks_client
        elif supabase_url and supabase_url.strip():
            jwks_url = f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
            self._jwks_client = PyJWKClient(jwks_url, cache_keys=True)
        else:
            self._jwks_client = None

    def verify_token(self, token: str) -> AuthenticatedUser:
        """Validate JWT signature, expiration, and audience; return AuthenticatedUser."""
        if not token or not token.strip():
            raise InvalidJwtError("Empty Bearer token.")

        try:
            header = jwt.get_unverified_header(token)
        except PyJWTError as exc:
            raise InvalidJwtError("Malformed JWT header.") from exc

        alg = str(header.get("alg", ""))
        try:
            if alg in _ASYMMETRIC_ALGS:
                if self._jwks_client is None:
                    raise InvalidJwtError("JWKS verifier is not configured (missing SUPABASE_URL).")
                signing_key = self._jwks_client.get_signing_key_from_jwt(token)
                payload = jwt.decode(
                    token,
                    signing_key.key,
                    algorithms=[alg],
                    audience=self._audience,
                )
            elif alg == "HS256":
                if self._jwt_secret is None:
                    raise InvalidJwtError("HS256 JWT secret fallback is not configured.")
                payload = jwt.decode(
                    token,
                    self._jwt_secret,
                    algorithms=["HS256"],
                    audience=self._audience,
                )
            else:
                raise InvalidJwtError(f"Unsupported JWT algorithm: {alg or 'none'}.")
        except InvalidJwtError:
            raise
        except PyJWTError as exc:
            raise InvalidJwtError(f"Invalid or expired JWT: {exc}") from exc

        sub = payload.get("sub")
        if not isinstance(sub, str) or not sub.strip():
            raise InvalidJwtError("JWT is missing a valid 'sub' claim.")

        email_raw = payload.get("email")
        role_raw = payload.get("role")
        return AuthenticatedUser(
            user_id=sub.strip(),
            email=email_raw if isinstance(email_raw, str) else None,
            role=role_raw if isinstance(role_raw, str) else None,
        )


def get_jwt_verifier(request: Request) -> SupabaseJwtVerifier:
    """Resolve the active SupabaseJwtVerifier from application state."""
    from solia.presentation.dependencies import get_container

    return get_container(request).jwt_verifier


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    verifier: SupabaseJwtVerifier = Depends(get_jwt_verifier),
) -> AuthenticatedUser:
    """FastAPI dependency enforcing a valid Supabase Auth Bearer JWT."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return verifier.verify_token(credentials.credentials)
    except InvalidJwtError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
