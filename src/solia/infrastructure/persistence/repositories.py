"""Concrete SQLAlchemy 2.0 repositories implementing Solia's persistence ports."""

import json
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from solia.application.ports.persistence import (
    CompanyRecord,
    PersistedReceiptRecord,
    SeriesRecord,
)
from solia.domain.catalog import Product
from solia.domain.exceptions import (
    DomainValidationError,
    DuplicateResourceError,
    ResourceNotFoundError,
)
from solia.domain.models import (
    CalculatedLineItem,
    CompanyProfile,
    CreditNoteReasonCode,
    Customer,
    CustomerIdType,
    DocumentType,
    Receipt,
    ReceiptTotals,
)
from solia.domain.state_machine import ReceiptStatus
from solia.domain.text import matches_diacritic_insensitive
from solia.infrastructure.persistence.orm_models import (
    CompanyORM,
    DocumentSeriesORM,
    ProductORM,
    ReceiptItemORM,
    ReceiptORM,
)

_TWO_DECIMALS = Decimal("0.01")
_TEN_DECIMALS = Decimal("0.0000000001")


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def _quantize_2(value: Decimal) -> Decimal:
    return Decimal(value).quantize(_TWO_DECIMALS, rounding=ROUND_HALF_UP)


def _quantize_10(value: Decimal) -> Decimal:
    return Decimal(value).quantize(_TEN_DECIMALS, rounding=ROUND_HALF_UP)


def _company_orm_to_record(row: CompanyORM) -> CompanyRecord:
    return CompanyRecord(
        id=row.id,
        profile=CompanyProfile(
            ruc=row.ruc,
            legal_name=row.legal_name,
            trade_name=row.trade_name,
            ubigeo=row.ubigeo,
            address=row.address,
            department=row.department,
            province=row.province,
            district=row.district,
            address_type_code=row.address_type_code,
        ),
        sunat_env=row.sunat_env,
        sol_user=row.sol_user,
        sol_password_encrypted=row.sol_password_encrypted,
        pfx_encrypted=row.pfx_encrypted,
        pfx_password_encrypted=row.pfx_password_encrypted,
        is_active=row.is_active,
        catalog_company_id=row.catalog_company_id,
    )


def _series_orm_to_record(row: DocumentSeriesORM) -> SeriesRecord:
    return SeriesRecord(
        id=row.id,
        company_id=row.company_id,
        document_type=DocumentType(row.document_type),
        series=row.series,
        current_correlative=row.current_correlative,
        is_active=row.is_active,
    )


def _product_orm_to_domain(row: ProductORM) -> Product:
    return Product(
        id=row.id,
        company_id=row.company_id,
        canonical_name=row.canonical_name,
        category=row.category,
        suggested_price=_quantize_2(row.suggested_price),
        min_price=_quantize_2(row.min_price) if row.min_price is not None else None,
        is_active=row.is_active,
    )


def _receipt_orm_to_record(row: ReceiptORM) -> PersistedReceiptRecord:
    company_profile = CompanyProfile(
        ruc=row.company.ruc,
        legal_name=row.company.legal_name,
        trade_name=row.company.trade_name,
        ubigeo=row.company.ubigeo,
        address=row.company.address,
        department=row.company.department,
        province=row.company.province,
        district=row.company.district,
        address_type_code=row.company.address_type_code,
    )
    customer = Customer(
        id_type=CustomerIdType(row.customer_id_type),
        id_number=row.customer_id_number,
        legal_name=row.customer_legal_name,
    )
    calculated_items = tuple(
        CalculatedLineItem(
            description=item.description,
            unit_code=item.unit_code,
            quantity=Decimal(item.quantity).normalize(),
            unit_value_excl_igv=_quantize_10(item.unit_value_excl_igv),
            unit_price_incl_igv=_quantize_2(item.unit_price_incl_igv),
            line_extension_amount=_quantize_2(item.line_extension_amount),
            igv_amount=_quantize_2(item.igv_amount),
            line_total_amount=_quantize_2(item.line_total_amount),
        )
        for item in row.items
    )
    totals = ReceiptTotals(
        items=calculated_items,
        op_gravada=_quantize_2(row.op_gravada),
        total_igv=_quantize_2(row.total_igv),
        payable_total=_quantize_2(row.payable_total),
        currency=row.currency,
        igv_rate=_quantize_2(row.igv_rate),
    )
    raw_notes = json.loads(row.sunat_notes_json)
    notes = tuple(str(note) for note in raw_notes)

    receipt = Receipt(
        document_type=DocumentType(row.document_type),
        series=row.series,
        correlative=row.correlative,
        issue_date=row.issue_date,
        issue_time=row.issue_time,
        company=company_profile,
        customer=customer,
        totals=totals,
        status=ReceiptStatus(row.status),
        digest_value=row.digest_value,
        sunat_code=row.sunat_code,
        sunat_description=row.sunat_description,
        sunat_notes=notes,
        reference_document_type=(
            DocumentType(row.reference_document_type)
            if row.reference_document_type is not None
            else None
        ),
        reference_series=row.reference_series,
        reference_correlative=row.reference_correlative,
        credit_note_reason_code=(
            CreditNoteReasonCode(row.credit_note_reason_code)
            if row.credit_note_reason_code is not None
            else None
        ),
        credit_note_reason_description=row.credit_note_reason_description,
    )
    return PersistedReceiptRecord(
        id=row.id,
        company_id=row.company_id,
        reference_receipt_id=row.reference_receipt_id,
        receipt=receipt,
        xml_storage_path=row.xml_storage_path,
        cdr_storage_path=row.cdr_storage_path,
        created_at=_to_utc(row.created_at),
        item_product_ids=tuple(item.product_id for item in row.items),
    )


class SqlAlchemyCompanyRepository:
    """SQLAlchemy implementation of CompanyRepositoryPort with FOR UPDATE numbering."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def _validate_catalog_delegation_target(
        self,
        session: Session,
        company_id: UUID,
        catalog_company_id: UUID | None,
    ) -> None:
        if catalog_company_id is None:
            return
        if catalog_company_id == company_id:
            raise DomainValidationError("A company cannot delegate its catalog to itself.")

        visited: set[UUID] = {company_id}
        current_id: UUID | None = catalog_company_id
        while current_id is not None:
            if current_id in visited:
                raise DomainValidationError(
                    "Circular catalog delegation is not allowed."
                )
            visited.add(current_id)
            target_row = session.get(CompanyORM, current_id)
            if target_row is None:
                raise ResourceNotFoundError(
                    f"Catalog target company {catalog_company_id} not found."
                )
            current_id = target_row.catalog_company_id

    def create_company(self, record: CompanyRecord) -> CompanyRecord:
        row = CompanyORM(
            id=record.id,
            catalog_company_id=record.catalog_company_id,
            ruc=record.profile.ruc,
            legal_name=record.profile.legal_name,
            trade_name=record.profile.trade_name,
            ubigeo=record.profile.ubigeo,
            address=record.profile.address,
            department=record.profile.department,
            province=record.profile.province,
            district=record.profile.district,
            address_type_code=record.profile.address_type_code,
            sunat_env=record.sunat_env,
            sol_user=record.sol_user,
            sol_password_encrypted=record.sol_password_encrypted,
            pfx_encrypted=record.pfx_encrypted,
            pfx_password_encrypted=record.pfx_password_encrypted,
            is_active=record.is_active,
        )
        try:
            with self._session_factory() as session, session.begin():
                self._validate_catalog_delegation_target(
                    session,
                    record.id,
                    record.catalog_company_id,
                )
                session.add(row)
                session.flush()
                return _company_orm_to_record(row)
        except IntegrityError as exc:
            raise DuplicateResourceError(
                f"Company with RUC {record.profile.ruc} already exists."
            ) from exc

    def set_catalog_company(
        self,
        company_id: UUID,
        catalog_company_id: UUID | None,
    ) -> CompanyRecord:
        with self._session_factory() as session, session.begin():
            row = session.get(CompanyORM, company_id)
            if row is None:
                raise ResourceNotFoundError(f"Company {company_id} not found.")
            self._validate_catalog_delegation_target(session, company_id, catalog_company_id)
            row.catalog_company_id = catalog_company_id
            session.flush()
            return _company_orm_to_record(row)

    def set_company_active(self, company_id: UUID, is_active: bool) -> CompanyRecord:
        with self._session_factory() as session, session.begin():
            row = session.get(CompanyORM, company_id)
            if row is None:
                raise ResourceNotFoundError(f"Company {company_id} not found.")
            row.is_active = is_active
            session.flush()
            return _company_orm_to_record(row)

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
        with self._session_factory() as session, session.begin():
            row = session.get(CompanyORM, company_id)
            if row is None:
                raise ResourceNotFoundError(f"Company {company_id} not found.")
            row.sunat_env = sunat_env
            row.sol_user = sol_user
            row.sol_password_encrypted = sol_password_encrypted
            row.pfx_encrypted = pfx_encrypted
            row.pfx_password_encrypted = pfx_password_encrypted
            session.flush()
            return _company_orm_to_record(row)

    def get_company_by_id(self, company_id: UUID) -> CompanyRecord | None:
        with self._session_factory() as session:
            row = session.get(CompanyORM, company_id)
            return _company_orm_to_record(row) if row is not None else None

    def get_company_by_ruc(self, ruc: str) -> CompanyRecord | None:
        with self._session_factory() as session:
            stmt = select(CompanyORM).where(CompanyORM.ruc == ruc)
            row = session.execute(stmt).scalar_one_or_none()
            return _company_orm_to_record(row) if row is not None else None

    def list_active_companies(self) -> list[CompanyRecord]:
        with self._session_factory() as session:
            stmt = (
                select(CompanyORM)
                .where(CompanyORM.is_active.is_(True))
                .order_by(CompanyORM.legal_name.asc())
            )
            rows = session.execute(stmt).scalars().all()
            return [_company_orm_to_record(row) for row in rows]

    def create_series(self, record: SeriesRecord) -> SeriesRecord:
        row = DocumentSeriesORM(
            id=record.id,
            company_id=record.company_id,
            document_type=record.document_type.value,
            series=record.series,
            current_correlative=record.current_correlative,
            is_active=record.is_active,
        )
        try:
            with self._session_factory() as session, session.begin():
                session.add(row)
                session.flush()
                return _series_orm_to_record(row)
        except IntegrityError as exc:
            raise DuplicateResourceError(
                f"Series {record.series} ({record.document_type.value}) already exists for company."
            ) from exc

    def list_series(self, company_id: UUID) -> list[SeriesRecord]:
        with self._session_factory() as session:
            stmt = (
                select(DocumentSeriesORM)
                .where(DocumentSeriesORM.company_id == company_id)
                .order_by(DocumentSeriesORM.document_type.asc(), DocumentSeriesORM.series.asc())
            )
            rows = session.execute(stmt).scalars().all()
            return [_series_orm_to_record(row) for row in rows]

    def allocate_next_correlative(
        self,
        company_id: UUID,
        document_type: DocumentType,
        series: str,
    ) -> int:
        """Atomically lock the series row (SELECT ... FOR UPDATE) and increment correlative."""
        with self._session_factory() as session, session.begin():
            stmt = (
                select(DocumentSeriesORM)
                .where(
                    DocumentSeriesORM.company_id == company_id,
                    DocumentSeriesORM.document_type == document_type.value,
                    DocumentSeriesORM.series == series,
                    DocumentSeriesORM.is_active.is_(True),
                )
                .with_for_update()
            )
            row = session.execute(stmt).scalar_one_or_none()
            if row is None:
                raise ResourceNotFoundError(
                    f"Active series {series} for document type {document_type.value} not found."
                )
            row.current_correlative += 1
            session.flush()
            return row.current_correlative


class SqlAlchemyProductRepository:
    """SQLAlchemy implementation of ProductRepositoryPort with strict tenant scoping."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create_product(self, product: Product) -> Product:
        row = ProductORM(
            id=product.id,
            company_id=product.company_id,
            canonical_name=product.canonical_name.strip(),
            category=product.category.strip() if product.category is not None else None,
            suggested_price=_quantize_2(product.suggested_price),
            min_price=_quantize_2(product.min_price) if product.min_price is not None else None,
            is_active=product.is_active,
        )
        try:
            with self._session_factory() as session, session.begin():
                session.add(row)
                session.flush()
                return _product_orm_to_domain(row)
        except IntegrityError as exc:
            raise DuplicateResourceError(
                f"Product '{product.canonical_name}' already exists for this company."
            ) from exc

    def update_product(self, product: Product) -> Product:
        try:
            with self._session_factory() as session, session.begin():
                stmt = select(ProductORM).where(
                    ProductORM.id == product.id,
                    ProductORM.company_id == product.company_id,
                )
                row = session.execute(stmt).scalar_one_or_none()
                if row is None:
                    raise ResourceNotFoundError(f"Product {product.id} not found for company.")
                row.canonical_name = product.canonical_name.strip()
                row.category = product.category.strip() if product.category is not None else None
                row.suggested_price = _quantize_2(product.suggested_price)
                row.min_price = (
                    _quantize_2(product.min_price) if product.min_price is not None else None
                )
                row.is_active = product.is_active
                session.flush()
                return _product_orm_to_domain(row)
        except IntegrityError as exc:
            raise DuplicateResourceError(
                f"Product '{product.canonical_name}' already exists for this company."
            ) from exc

    def get_product_by_id(self, company_id: UUID, product_id: UUID) -> Product | None:
        with self._session_factory() as session:
            stmt = select(ProductORM).where(
                ProductORM.id == product_id,
                ProductORM.company_id == company_id,
            )
            row = session.execute(stmt).scalar_one_or_none()
            return _product_orm_to_domain(row) if row is not None else None

    def search_products(self, company_id: UUID, query: str) -> list[Product]:
        with self._session_factory() as session:
            stmt = (
                select(ProductORM)
                .where(
                    ProductORM.company_id == company_id,
                    ProductORM.is_active.is_(True),
                )
                .order_by(ProductORM.canonical_name.asc())
            )
            rows = session.execute(stmt).scalars().all()
            return [
                _product_orm_to_domain(row)
                for row in rows
                if matches_diacritic_insensitive(query, row.canonical_name, row.category)
            ]

    def list_active_products(self, company_id: UUID) -> list[Product]:
        with self._session_factory() as session:
            stmt = (
                select(ProductORM)
                .where(
                    ProductORM.company_id == company_id,
                    ProductORM.is_active.is_(True),
                )
                .order_by(ProductORM.canonical_name.asc())
            )
            rows = session.execute(stmt).scalars().all()
            return [_product_orm_to_domain(row) for row in rows]


class SqlAlchemyReceiptRepository:
    """SQLAlchemy implementation of ReceiptRepositoryPort for receipts and line snapshots."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def save_receipt(self, record: PersistedReceiptRecord) -> PersistedReceiptRecord:
        receipt = record.receipt
        product_ids = record.item_product_ids
        if product_ids and len(product_ids) != len(receipt.totals.items):
            raise ValueError("item_product_ids length must match receipt items length.")

        row = ReceiptORM(
            id=record.id,
            company_id=record.company_id,
            reference_receipt_id=record.reference_receipt_id,
            document_type=receipt.document_type.value,
            series=receipt.series,
            correlative=receipt.correlative,
            issue_date=receipt.issue_date,
            issue_time=receipt.issue_time,
            customer_id_type=receipt.customer.id_type.value,
            customer_id_number=receipt.customer.id_number,
            customer_legal_name=receipt.customer.legal_name,
            currency=receipt.totals.currency,
            igv_rate=receipt.totals.igv_rate,
            op_gravada=receipt.totals.op_gravada,
            total_igv=receipt.totals.total_igv,
            payable_total=receipt.totals.payable_total,
            status=receipt.status.value,
            digest_value=receipt.digest_value,
            sunat_code=receipt.sunat_code,
            sunat_description=receipt.sunat_description,
            sunat_notes_json=json.dumps(list(receipt.sunat_notes)),
            reference_document_type=(
                receipt.reference_document_type.value
                if receipt.reference_document_type is not None
                else None
            ),
            reference_series=receipt.reference_series,
            reference_correlative=receipt.reference_correlative,
            credit_note_reason_code=(
                receipt.credit_note_reason_code.value
                if receipt.credit_note_reason_code is not None
                else None
            ),
            credit_note_reason_description=receipt.credit_note_reason_description,
            xml_storage_path=record.xml_storage_path,
            cdr_storage_path=record.cdr_storage_path,
            created_at=record.created_at,
        )
        for index, item in enumerate(receipt.totals.items, start=1):
            linked_product_id = product_ids[index - 1] if product_ids else None
            row.items.append(
                ReceiptItemORM(
                    product_id=linked_product_id,
                    line_number=index,
                    description=item.description,
                    unit_code=item.unit_code,
                    quantity=item.quantity,
                    unit_value_excl_igv=item.unit_value_excl_igv,
                    unit_price_incl_igv=item.unit_price_incl_igv,
                    line_extension_amount=item.line_extension_amount,
                    igv_amount=item.igv_amount,
                    line_total_amount=item.line_total_amount,
                )
            )

        try:
            with self._session_factory() as session, session.begin():
                session.add(row)
                session.flush()
                stmt = (
                    select(ReceiptORM)
                    .options(selectinload(ReceiptORM.company), selectinload(ReceiptORM.items))
                    .where(ReceiptORM.id == row.id)
                )
                persisted = session.execute(stmt).scalar_one()
                return _receipt_orm_to_record(persisted)
        except IntegrityError as exc:
            raise DuplicateResourceError(
                f"Receipt {receipt.document_number} ({receipt.document_type.value}) already exists."
            ) from exc

    def update_receipt(self, record: PersistedReceiptRecord) -> PersistedReceiptRecord:
        with self._session_factory() as session, session.begin():
            stmt = (
                select(ReceiptORM)
                .options(selectinload(ReceiptORM.company), selectinload(ReceiptORM.items))
                .where(ReceiptORM.id == record.id)
            )
            row = session.execute(stmt).scalar_one_or_none()
            if row is None:
                raise ResourceNotFoundError(f"Receipt {record.id} not found.")
            row.status = record.receipt.status.value
            row.digest_value = record.receipt.digest_value
            row.sunat_code = record.receipt.sunat_code
            row.sunat_description = record.receipt.sunat_description
            row.sunat_notes_json = json.dumps(list(record.receipt.sunat_notes))
            row.xml_storage_path = record.xml_storage_path
            row.cdr_storage_path = record.cdr_storage_path
            session.flush()
            return _receipt_orm_to_record(row)

    def get_receipt_by_id(self, receipt_id: UUID) -> PersistedReceiptRecord | None:
        with self._session_factory() as session:
            stmt = (
                select(ReceiptORM)
                .options(selectinload(ReceiptORM.company), selectinload(ReceiptORM.items))
                .where(ReceiptORM.id == receipt_id)
            )
            row = session.execute(stmt).scalar_one_or_none()
            return _receipt_orm_to_record(row) if row is not None else None

    def list_receipts(
        self,
        company_id: UUID,
        *,
        document_type: DocumentType | None = None,
        status: ReceiptStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[PersistedReceiptRecord]:
        with self._session_factory() as session:
            stmt = (
                select(ReceiptORM)
                .options(selectinload(ReceiptORM.company), selectinload(ReceiptORM.items))
                .where(ReceiptORM.company_id == company_id)
            )
            if document_type is not None:
                stmt = stmt.where(ReceiptORM.document_type == document_type.value)
            if status is not None:
                stmt = stmt.where(ReceiptORM.status == status.value)
            if date_from is not None:
                stmt = stmt.where(ReceiptORM.issue_date >= date_from)
            if date_to is not None:
                stmt = stmt.where(ReceiptORM.issue_date <= date_to)
            stmt = stmt.order_by(ReceiptORM.created_at.desc())
            rows = session.execute(stmt).scalars().all()
            return [_receipt_orm_to_record(row) for row in rows]

    def has_accepted_credit_note(self, original_receipt_id: UUID) -> bool:
        with self._session_factory() as session:
            stmt = select(ReceiptORM.id).where(
                ReceiptORM.reference_receipt_id == original_receipt_id,
                ReceiptORM.document_type == DocumentType.CREDIT_NOTE.value,
                ReceiptORM.status == ReceiptStatus.ACCEPTED.value,
            )
            return session.execute(stmt).first() is not None

    def find_latest_customer_name(
        self,
        company_id: UUID,
        id_type: CustomerIdType,
        id_number: str,
    ) -> str | None:
        with self._session_factory() as session:
            stmt = (
                select(ReceiptORM.customer_legal_name)
                .where(
                    ReceiptORM.company_id == company_id,
                    ReceiptORM.customer_id_type == id_type.value,
                    ReceiptORM.customer_id_number == id_number.strip(),
                )
                .order_by(ReceiptORM.created_at.desc())
                .limit(1)
            )
            value = session.execute(stmt).scalar_one_or_none()
            return value.strip() if isinstance(value, str) and value.strip() else None
