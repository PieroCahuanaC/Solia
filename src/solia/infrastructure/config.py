"""Application environment configuration loader backed by python-dotenv."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_SUNAT_ENV = "beta"
DEFAULT_SUNAT_BETA_WSDL = "https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService?wsdl"
DEFAULT_STORAGE_BUCKET = "sunat-artifacts"


@dataclass(frozen=True)
class AppSettings:
    """Typed environment settings with safe defaults for offline test execution."""

    sunat_env: str = DEFAULT_SUNAT_ENV
    sunat_wsdl_url: str = DEFAULT_SUNAT_BETA_WSDL
    database_url: str | None = None
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_storage_bucket: str = DEFAULT_STORAGE_BUCKET
    solia_master_key: str | None = None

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
        solia_master_key=os.getenv("SOLIA_MASTER_KEY", "").strip() or None,
    )
