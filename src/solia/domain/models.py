"""Immutable domain value objects for Peruvian electronic receipts."""

from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal
from enum import StrEnum

from solia.domain.exceptions import DomainValidationError
from solia.domain.state_machine import ReceiptStatus


def _require_decimal(value: object, field_name: str) -> Decimal:
    """Validate that a numeric domain input is a finite Decimal and never a float."""
    if isinstance(value, float):
        raise DomainValidationError(
            f"{field_name} must be a Decimal, not float; floating-point arithmetic is forbidden."
        )
    if not isinstance(value, Decimal):
        raise DomainValidationError(f"{field_name} must be a Decimal.")
    if not value.is_finite():
        raise DomainValidationError(f"{field_name} must be a finite Decimal.")
    return value


def _require_non_empty(value: str, field_name: str) -> None:
    """Validate that a string field is non-empty after stripping whitespace."""
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} must be a non-empty string.")


def _require_digits(value: str, length: int, field_name: str) -> None:
    """Validate that a string consists exclusively of ASCII digits of exact length."""
    if (
        not isinstance(value, str)
        or len(value) != length
        or not value.isascii()
        or not value.isdigit()
    ):
        raise DomainValidationError(f"{field_name} must be exactly {length} numeric digits.")


class DocumentType(StrEnum):
    """SUNAT Catalog 01 electronic receipt document types supported in MVP v1.0."""

    FACTURA = "01"
    BOLETA = "03"


class CustomerIdType(StrEnum):
    """SUNAT Catalog 06 customer identity document types."""

    DNI = "1"
    RUC = "6"
    NONE = "-"


@dataclass(frozen=True)
class LineItemInput:
    """Input representation of a single taxable receipt line item."""

    description: str
    quantity: Decimal
    unit_price: Decimal
    igv_included: bool = True
    unit_code: str = "NIU"

    def __post_init__(self) -> None:
        _require_non_empty(self.description, "description")
        _require_non_empty(self.unit_code, "unit_code")

        quantity = _require_decimal(self.quantity, "quantity")
        unit_price = _require_decimal(self.unit_price, "unit_price")

        if quantity <= Decimal("0"):
            raise DomainValidationError("quantity must be strictly greater than zero.")
        if unit_price <= Decimal("0"):
            raise DomainValidationError("unit_price must be strictly greater than zero.")


@dataclass(frozen=True)
class CalculatedLineItem:
    """Deterministically calculated line item ready for UBL 2.1 and PDF rendering."""

    description: str
    unit_code: str
    quantity: Decimal
    unit_value_excl_igv: Decimal
    unit_price_incl_igv: Decimal
    line_extension_amount: Decimal
    igv_amount: Decimal
    line_total_amount: Decimal


@dataclass(frozen=True)
class ReceiptTotals:
    """Aggregated deterministic totals for a PEN taxable receipt."""

    items: tuple[CalculatedLineItem, ...]
    op_gravada: Decimal
    total_igv: Decimal
    payable_total: Decimal
    currency: str = "PEN"
    igv_rate: Decimal = Decimal("0.18")


@dataclass(frozen=True)
class CompanyProfile:
    """Issuer taxpayer fiscal profile for UBL 2.1 AccountingSupplierParty."""

    ruc: str
    legal_name: str
    trade_name: str
    ubigeo: str
    address: str
    department: str
    province: str
    district: str
    address_type_code: str = "0000"

    def __post_init__(self) -> None:
        _require_digits(self.ruc, 11, "company.ruc")
        _require_non_empty(self.legal_name, "company.legal_name")
        _require_non_empty(self.trade_name, "company.trade_name")
        _require_digits(self.ubigeo, 6, "company.ubigeo")
        _require_non_empty(self.address, "company.address")
        _require_non_empty(self.department, "company.department")
        _require_non_empty(self.province, "company.province")
        _require_non_empty(self.district, "company.district")
        _require_digits(self.address_type_code, 4, "company.address_type_code")


@dataclass(frozen=True)
class Customer:
    """Buyer identification and legal name for UBL 2.1 AccountingCustomerParty."""

    id_type: CustomerIdType
    id_number: str
    legal_name: str

    def __post_init__(self) -> None:
        _require_non_empty(self.legal_name, "customer.legal_name")
        if self.id_type == CustomerIdType.RUC:
            _require_digits(self.id_number, 11, "customer.id_number")
        elif self.id_type == CustomerIdType.DNI:
            _require_digits(self.id_number, 8, "customer.id_number")
        else:
            _require_non_empty(self.id_number, "customer.id_number")


@dataclass(frozen=True)
class Receipt:
    """Electronic receipt aggregate with lifecycle state and SUNAT response metadata."""

    document_type: DocumentType
    series: str
    correlative: int
    issue_date: date
    issue_time: time
    company: CompanyProfile
    customer: Customer
    totals: ReceiptTotals
    status: ReceiptStatus = ReceiptStatus.DRAFT
    digest_value: str | None = None
    sunat_code: str | None = None
    sunat_description: str | None = None
    sunat_notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_non_empty(self.series, "series")
        if len(self.series) != 4:
            raise DomainValidationError("series must be exactly 4 characters (e.g., F001, B001).")
        if self.document_type == DocumentType.FACTURA and not self.series.startswith("F"):
            raise DomainValidationError("Factura series must start with 'F'.")
        if self.document_type == DocumentType.BOLETA and not self.series.startswith("B"):
            raise DomainValidationError("Boleta series must start with 'B'.")
        if isinstance(self.correlative, bool) or self.correlative <= 0:
            raise DomainValidationError("correlative must be a positive integer.")
        if self.document_type == DocumentType.FACTURA and (
            self.customer.id_type != CustomerIdType.RUC
            or len(self.customer.id_number) != 11
            or not self.customer.id_number.isdigit()
        ):
            raise DomainValidationError("Factura (01) requires a customer with an 11-digit RUC.")

    @property
    def document_number(self) -> str:
        """Return the SUNAT receipt identifier in SERIES-CORRELATIVE format."""
        return f"{self.series}-{self.correlative}"

    @property
    def sunat_filename(self) -> str:
        """Return the SUNAT base filename without extension: RUC-TYPE-SERIES-CORRELATIVE."""
        return f"{self.company.ruc}-{self.document_type.value}-{self.series}-{self.correlative}"
