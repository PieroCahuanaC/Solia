"""Application environment configuration loader backed by python-dotenv."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_SUNAT_ENV = "beta"
DEFAULT_SUNAT_BETA_WSDL = "https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService?wsdl"
DEFAULT_STORAGE_BUCKET = "sunat-artifacts"
DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
)
DEFAULT_PUBLIC_BASE_URL = "http://localhost:8000"
DEFAULT_SHARE_LINK_TTL_SECONDS = 604_800  # 7 days
DEFAULT_LLM_PROVIDER = "gemini"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_IDENTITY_API_BASE_URL = "https://api.decolecta.com/v1"


@dataclass(frozen=True)
class AppSettings:
    """Typed environment settings with safe defaults for offline test execution."""

    sunat_env: str = DEFAULT_SUNAT_ENV
    sunat_wsdl_url: str = DEFAULT_SUNAT_BETA_WSDL
    database_url: str | None = None
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_storage_bucket: str = DEFAULT_STORAGE_BUCKET
    supabase_jwt_secret: str | None = None
    solia_master_key: str | None = None
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    public_base_url: str = DEFAULT_PUBLIC_BASE_URL
    share_link_ttl_seconds: int = DEFAULT_SHARE_LINK_TTL_SECONDS
    llm_provider: str = DEFAULT_LLM_PROVIDER
    gemini_api_key: str | None = None
    gemini_model: str = DEFAULT_GEMINI_MODEL
    groq_api_key: str | None = None
    groq_model: str = DEFAULT_GROQ_MODEL
    identity_api_token: str | None = None
    identity_api_base_url: str = DEFAULT_IDENTITY_API_BASE_URL

    @property
    def has_database_config(self) -> bool:
        """Return True when DATABASE_URL is configured."""
        return bool(self.database_url and self.database_url.strip())

    @property
    def has_supabase_storage_config(self) -> bool:
        """Return True when Supabase Storage REST credentials are configured."""
        return bool(
            self.supabase_url
            and self.supabase_url.strip()
            and self.supabase_service_role_key
            and self.supabase_service_role_key.strip()
        )


def normalize_database_url(database_url: str) -> str:
    """Ensure PostgreSQL URLs use the SQLAlchemy psycopg v3 dialect driver."""
    trimmed = database_url.strip()
    if trimmed.startswith("postgres://"):
        return "postgresql+psycopg://" + trimmed.removeprefix("postgres://")
    if trimmed.startswith("postgresql://"):
        return "postgresql+psycopg://" + trimmed.removeprefix("postgresql://")
    return trimmed


def _parse_cors_origins(raw: str | None) -> tuple[str, ...]:
    if not raw or not raw.strip():
        return DEFAULT_CORS_ORIGINS
    parsed = tuple(origin.strip() for origin in raw.split(",") if origin.strip())
    return parsed or DEFAULT_CORS_ORIGINS


def _parse_positive_int(raw: str | None, default: int) -> int:
    if not raw or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return value if value > 0 else default


def load_settings(dotenv_path: Path | str | None = None, *, override: bool = False) -> AppSettings:
    """Load environment variables from .env (if present) without failing when unset."""
    load_dotenv(dotenv_path=dotenv_path, override=override)

    raw_db_url = os.getenv("DATABASE_URL")
    normalized_db_url = normalize_database_url(raw_db_url) if raw_db_url else None

    return AppSettings(
        sunat_env=os.getenv("SUNAT_ENV", DEFAULT_SUNAT_ENV).strip() or DEFAULT_SUNAT_ENV,
        sunat_wsdl_url=(
            os.getenv("SUNAT_WSDL_URL", DEFAULT_SUNAT_BETA_WSDL).strip()
            or DEFAULT_SUNAT_BETA_WSDL
        ),
        database_url=normalized_db_url,
        supabase_url=os.getenv("SUPABASE_URL", "").strip() or None,
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip() or None,
        supabase_storage_bucket=(
            os.getenv("SUPABASE_STORAGE_BUCKET", DEFAULT_STORAGE_BUCKET).strip()
            or DEFAULT_STORAGE_BUCKET
        ),
        supabase_jwt_secret=os.getenv("SUPABASE_JWT_SECRET", "").strip() or None,
        solia_master_key=os.getenv("SOLIA_MASTER_KEY", "").strip() or None,
        cors_origins=_parse_cors_origins(os.getenv("CORS_ORIGINS")),
        public_base_url=(
            os.getenv("PUBLIC_BASE_URL", DEFAULT_PUBLIC_BASE_URL).strip().rstrip("/")
            or DEFAULT_PUBLIC_BASE_URL
        ),
        share_link_ttl_seconds=_parse_positive_int(
            os.getenv("SHARE_LINK_TTL_SECONDS"),
            DEFAULT_SHARE_LINK_TTL_SECONDS,
        ),
        llm_provider=(
            os.getenv("LLM_PROVIDER", DEFAULT_LLM_PROVIDER).strip().lower() or DEFAULT_LLM_PROVIDER
        ),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip() or None,
        gemini_model=(
            os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        ),
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip() or None,
        groq_model=os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip() or DEFAULT_GROQ_MODEL,
        identity_api_token=os.getenv("IDENTITY_API_TOKEN", "").strip() or None,
        identity_api_base_url=(
            os.getenv("IDENTITY_API_BASE_URL", DEFAULT_IDENTITY_API_BASE_URL).strip().rstrip("/")
            or DEFAULT_IDENTITY_API_BASE_URL
        ),
    )
