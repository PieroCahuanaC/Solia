"""SQLAlchemy 2.0 Declarative ORM models for Solia's 5 core multi-RUC tables."""

from datetime import UTC, date, datetime, time
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all Solia relational tables."""


class CompanyORM(Base):
    """Multi-RUC taxpayer tenant with encrypted SUNAT SOL and PKCS#12 secrets."""

    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(
            "catalog_company_id IS NULL OR catalog_company_id <> id",
            name="ck_companies_no_self_catalog_delegation",
        ),
        Index("ix_companies_catalog_company_id", "catalog_company_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    catalog_company_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="SET NULL"),
        nullable=True,
    )
    ruc: Mapped[str] = mapped_column(String(11), nullable=False, unique=True)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    trade_name: Mapped[str] = mapped_column(String(200), nullable=False)
    ubigeo: Mapped[str] = mapped_column(String(6), nullable=False)
    address: Mapped[str] = mapped_column(String(300), nullable=False)
    department: Mapped[str] = mapped_column(String(100), nullable=False)
    province: Mapped[str] = mapped_column(String(100), nullable=False)
    district: Mapped[str] = mapped_column(String(100), nullable=False)
    address_type_code: Mapped[str] = mapped_column(String(4), nullable=False, default="0000")
    sunat_env: Mapped[str] = mapped_column(String(16), nullable=False, default="beta")
    sol_user: Mapped[str] = mapped_column(String(64), nullable=False)
    sol_password_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    pfx_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    pfx_password_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    series_list: Mapped[list["DocumentSeriesORM"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    products: Mapped[list["ProductORM"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    receipts: Mapped[list["ReceiptORM"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )

    @property
    def effective_catalog_company_id(self) -> UUID:
        """Return the owning company ID for product catalog reads and writes."""
        return self.catalog_company_id or self.id


class DocumentSeriesORM(Base):
    """Per-RUC sequential correlative counter locked with SELECT ... FOR UPDATE."""

    __tablename__ = "document_series"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "document_type",
            "series",
            name="uq_document_series_company_type_series",
        ),
        Index("ix_document_series_company_id", "company_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    document_type: Mapped[str] = mapped_column(String(2), nullable=False)
    series: Mapped[str] = mapped_column(String(4), nullable=False)
    current_correlative: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    company: Mapped[CompanyORM] = relationship(back_populates="series_list")


class ProductORM(Base):
    """Optional per-RUC anti-duplicate product catalog with soft min_price guardrail."""

    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "canonical_name",
            name="uq_products_company_canonical_name",
        ),
        Index("ix_products_company_canonical_name", "company_id", "canonical_name"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    suggested_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    min_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    company: Mapped[CompanyORM] = relationship(back_populates="products")


class ReceiptORM(Base):
    """Persisted electronic receipt header with SUNAT status, CDR metadata, and storage paths."""

    __tablename__ = "receipts"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "document_type",
            "series",
            "correlative",
            name="uq_receipts_company_type_series_correlative",
        ),
        Index("ix_receipts_company_issue_date", "company_id", "issue_date"),
        Index("ix_receipts_company_status", "company_id", "status"),
        Index("ix_receipts_reference_receipt_id", "reference_receipt_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    company_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    reference_receipt_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("receipts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    document_type: Mapped[str] = mapped_column(String(2), nullable=False)
    series: Mapped[str] = mapped_column(String(4), nullable=False)
    correlative: Mapped[int] = mapped_column(Integer, nullable=False)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    issue_time: Mapped[time] = mapped_column(Time, nullable=False)

    customer_id_type: Mapped[str] = mapped_column(String(1), nullable=False)
    customer_id_number: Mapped[str] = mapped_column(String(15), nullable=False)
    customer_legal_name: Mapped[str] = mapped_column(String(200), nullable=False)

    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="PEN")
    igv_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("0.1800")
    )
    op_gravada: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_igv: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    payable_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    status: Mapped[str] = mapped_column(String(32), nullable=False)
    digest_value: Mapped[str | None] = mapped_column(String(128), nullable=True)
    sunat_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sunat_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    sunat_notes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")

    reference_document_type: Mapped[str | None] = mapped_column(String(2), nullable=True)
    reference_series: Mapped[str | None] = mapped_column(String(4), nullable=True)
    reference_correlative: Mapped[int | None] = mapped_column(Integer, nullable=True)
    credit_note_reason_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    credit_note_reason_description: Mapped[str | None] = mapped_column(String(250), nullable=True)

    xml_storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cdr_storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    company: Mapped[CompanyORM] = relationship(back_populates="receipts")
    items: Mapped[list["ReceiptItemORM"]] = relationship(
        back_populates="receipt",
        cascade="all, delete-orphan",
        order_by="ReceiptItemORM.line_number",
    )


class ReceiptItemORM(Base):
    """Immutable historical snapshot of a single receipt line item."""

    __tablename__ = "receipt_items"
    __table_args__ = (Index("ix_receipt_items_receipt_id", "receipt_id"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    receipt_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("receipts.id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    unit_code: Mapped[str] = mapped_column(String(10), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    unit_value_excl_igv: Mapped[Decimal] = mapped_column(Numeric(18, 10), nullable=False)
    unit_price_incl_igv: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_extension_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    igv_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    receipt: Mapped[ReceiptORM] = relationship(back_populates="items")
