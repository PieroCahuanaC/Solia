"""Hexagonal persistence ports and DTOs for multi-RUC companies, products, and receipts."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from solia.domain.catalog import Product
from solia.domain.exceptions import DomainValidationError
from solia.domain.models import CompanyProfile, CustomerIdType, DocumentType, Receipt
from solia.domain.state_machine import ReceiptStatus


@dataclass(frozen=True)
class CompanyRecord:
    """Persisted multi-RUC tenant record with encrypted SUNAT credentials."""

    id: UUID
    profile: CompanyProfile
    sunat_env: str
    sol_user: str
    sol_password_encrypted: str
    pfx_encrypted: bytes
    pfx_password_encrypted: str
    is_active: bool = True
    catalog_company_id: UUID | None = None

    def __post_init__(self) -> None:
        if self.catalog_company_id is not None and self.catalog_company_id == self.id:
            raise DomainValidationError("A company cannot delegate its catalog to itself.")

    @property
    def effective_catalog_company_id(self) -> UUID:
        """Return the delegated catalog owner company ID, falling back to this company's ID."""
        return self.catalog_company_id or self.id


@dataclass(frozen=True)
class SeriesRecord:
    """Persisted sequential numbering counter per (company_id, document_type, series)."""

    id: UUID
    company_id: UUID
    document_type: DocumentType
    series: str
    current_correlative: int
    is_active: bool = True


@dataclass(frozen=True)
class PersistedReceiptRecord:
    """Persisted electronic receipt with storage pointers and optional Credit Note link."""

    id: UUID
    company_id: UUID
    reference_receipt_id: UUID | None
    receipt: Receipt
    xml_storage_path: str | None
    cdr_storage_path: str | None
    created_at: datetime
    item_product_ids: tuple[UUID | None, ...] = ()


class CompanyRepositoryPort(Protocol):
    """Repository port for multi-RUC tenants and atomic correlative series."""

    def create_company(self, record: CompanyRecord) -> CompanyRecord:
        """Persist a new tenant company; raise DuplicateResourceError on duplicate RUC."""
        ...

    def update_company_credentials(
        self,
        company_id: UUID,
        *,
        sunat_env: str,
        sol_user: str,
        sol_password_encrypted: str,
        pfx_encrypted: bytes,
        pfx_password_encrypted: str,
    ) -> CompanyRecord:
        """Rotate encrypted SUNAT SOL credentials, PKCS#12 certificate, and target environment."""
        ...

    def set_catalog_company(
        self,
        company_id: UUID,
        catalog_company_id: UUID | None,
    ) -> CompanyRecord:
        """Assign or clear shared catalog delegation for a company, preventing circular links."""
        ...

    def set_company_active(self, company_id: UUID, is_active: bool) -> CompanyRecord:
        """Activate or deactivate a multi-RUC company cleanly without deleting its history."""
        ...

    def get_company_by_id(self, company_id: UUID) -> CompanyRecord | None:
        """Fetch a tenant company by its UUID."""
        ...

    def get_company_by_ruc(self, ruc: str) -> CompanyRecord | None:
        """Fetch a tenant company by its 11-digit RUC."""
        ...

    def list_active_companies(self) -> list[CompanyRecord]:
        """Return all active tenant companies ordered by legal name."""
        ...

    def create_series(self, record: SeriesRecord) -> SeriesRecord:
        """Persist a new document series for a tenant company."""
        ...

    def list_series(self, company_id: UUID) -> list[SeriesRecord]:
        """Return all configured series for a given tenant company."""
        ...

    def allocate_next_correlative(
        self,
        company_id: UUID,
        document_type: DocumentType,
        series: str,
    ) -> int:
        """Atomically lock, increment, and return the next correlative number."""
        ...


class ProductRepositoryPort(Protocol):
    """Repository port for optional per-RUC anti-duplicate product catalogs."""

    def create_product(self, product: Product) -> Product:
        """Persist a new canonical catalog product for a tenant company."""
        ...

    def update_product(self, product: Product) -> Product:
        """Update an existing catalog product belonging to its tenant company."""
        ...

    def get_product_by_id(self, company_id: UUID, product_id: UUID) -> Product | None:
        """Fetch a catalog product scoped strictly to ``company_id``."""
        ...

    def search_products(self, company_id: UUID, query: str) -> list[Product]:
        """Search active catalog products by case-insensitive substring match."""
        ...

    def list_active_products(self, company_id: UUID) -> list[Product]:
        """List all active catalog products for ``company_id`` ordered by name."""
        ...


class ReceiptRepositoryPort(Protocol):
    """Repository port for persisted electronic receipts and immutable line snapshots."""

    def save_receipt(self, record: PersistedReceiptRecord) -> PersistedReceiptRecord:
        """Persist a new receipt and all its line-item snapshots."""
        ...

    def update_receipt(self, record: PersistedReceiptRecord) -> PersistedReceiptRecord:
        """Update mutable lifecycle fields (status, SUNAT response, CDR storage path)."""
        ...

    def get_receipt_by_id(self, receipt_id: UUID) -> PersistedReceiptRecord | None:
        """Fetch a persisted receipt and its line items by UUID."""
        ...

    def list_receipts(
        self,
        company_id: UUID,
        *,
        document_type: DocumentType | None = None,
        status: ReceiptStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[PersistedReceiptRecord]:
        """List persisted receipts for a tenant with optional type, status, and date filters."""
        ...

    def has_accepted_credit_note(self, original_receipt_id: UUID) -> bool:
        """Return True if an ACCEPTED Credit Note (07) already voids ``original_receipt_id``."""
        ...

    def find_latest_customer_name(
        self,
        company_id: UUID,
        id_type: CustomerIdType,
        id_number: str,
    ) -> str | None:
        """Return the most recently persisted legal name for a customer ID within a tenant."""
        ...
