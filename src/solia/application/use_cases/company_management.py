"""Use cases for multi-RUC company registration and default series initialization."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID, uuid4

from solia.application.ports.persistence import (
    CompanyRecord,
    CompanyRepositoryPort,
    SeriesRecord,
)
from solia.application.ports.security import SecretCipherPort
from solia.domain.exceptions import DomainValidationError
from solia.domain.models import CompanyProfile, DocumentType

DEFAULT_COMPANY_SERIES: tuple[tuple[DocumentType, str], ...] = (
    (DocumentType.FACTURA, "F001"),
    (DocumentType.BOLETA, "B001"),
    (DocumentType.CREDIT_NOTE, "FC01"),
    (DocumentType.CREDIT_NOTE, "BC01"),
)


@dataclass(frozen=True)
class RegisterCompanyResult:
    """Output of registering a new multi-RUC company and its initial series."""

    company: CompanyRecord
    series: tuple[SeriesRecord, ...]


class CompanyManagementUseCase:
    """Register multi-RUC tenants with encrypted credentials and default document series."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        secret_cipher: SecretCipherPort,
    ) -> None:
        self._company_repo = company_repo
        self._secret_cipher = secret_cipher

    def register_company(
        self,
        profile: CompanyProfile,
        sol_user: str,
        sol_password: str,
        pfx_bytes: bytes,
        pfx_password: str,
        sunat_env: str = "beta",
        initial_series: Sequence[tuple[DocumentType, str]] = DEFAULT_COMPANY_SERIES,
        catalog_company_id: UUID | None = None,
    ) -> RegisterCompanyResult:
        """Encrypt SUNAT secrets at rest, persist company, and initialize document series."""
        if not sol_user.strip():
            raise DomainValidationError("sol_user must be non-empty.")
        if not sol_password:
            raise DomainValidationError("sol_password must be non-empty.")
        if not pfx_bytes:
            raise DomainValidationError("pfx_bytes must be non-empty.")
        if sunat_env not in {"beta", "prod"}:
            raise DomainValidationError("sunat_env must be 'beta' or 'prod'.")

        company_id = uuid4()
        record = CompanyRecord(
            id=company_id,
            profile=profile,
            sunat_env=sunat_env,
            sol_user=sol_user.strip(),
            sol_password_encrypted=self._secret_cipher.encrypt_text(sol_password),
            pfx_encrypted=self._secret_cipher.encrypt_bytes(pfx_bytes),
            pfx_password_encrypted=self._secret_cipher.encrypt_text(pfx_password),
            is_active=True,
            catalog_company_id=catalog_company_id,
        )
        persisted_company = self._company_repo.create_company(record)

        created_series: list[SeriesRecord] = []
        for doc_type, series_code in initial_series:
            series_record = self._company_repo.create_series(
                SeriesRecord(
                    id=uuid4(),
                    company_id=persisted_company.id,
                    document_type=doc_type,
                    series=series_code,
                    current_correlative=0,
                    is_active=True,
                )
            )
            created_series.append(series_record)

        return RegisterCompanyResult(
            company=persisted_company,
            series=tuple(created_series),
        )

    def rotate_company_credentials(
        self,
        company_id: UUID,
        *,
        sol_user: str,
        sol_password: str,
        pfx_bytes: bytes,
        pfx_password: str,
        sunat_env: str,
    ) -> CompanyRecord:
        """Validate, encrypt, and rotate SUNAT credentials and certificate for an existing RUC."""
        if not sol_user.strip():
            raise DomainValidationError("sol_user must be non-empty.")
        if not sol_password:
            raise DomainValidationError("sol_password must be non-empty.")
        if not pfx_bytes:
            raise DomainValidationError("pfx_bytes must be non-empty.")
        if sunat_env not in {"beta", "prod"}:
            raise DomainValidationError("sunat_env must be 'beta' or 'prod'.")

        return self._company_repo.update_company_credentials(
            company_id=company_id,
            sunat_env=sunat_env,
            sol_user=sol_user.strip(),
            sol_password_encrypted=self._secret_cipher.encrypt_text(sol_password),
            pfx_encrypted=self._secret_cipher.encrypt_bytes(pfx_bytes),
            pfx_password_encrypted=self._secret_cipher.encrypt_text(pfx_password),
        )

    def set_catalog_company(
        self,
        company_id: UUID,
        catalog_company_id: UUID | None,
    ) -> CompanyRecord:
        """Delegate a company's product catalog to another company (or clear with None)."""
        if catalog_company_id is not None and catalog_company_id == company_id:
            raise DomainValidationError("A company cannot delegate its catalog to itself.")
        return self._company_repo.set_catalog_company(company_id, catalog_company_id)

    def set_company_active(self, company_id: UUID, is_active: bool) -> CompanyRecord:
        """Enable or disable a company cleanly (e.g., hiding Beta in production)."""
        return self._company_repo.set_company_active(company_id, is_active)

    def list_active_companies(self) -> list[CompanyRecord]:
        """Return all active multi-RUC tenants."""
        return self._company_repo.list_active_companies()

    def get_company_by_ruc(self, ruc: str) -> CompanyRecord | None:
        """Look up a registered tenant by its 11-digit RUC."""
        return self._company_repo.get_company_by_ruc(ruc)
