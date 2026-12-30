"""Persistence-aware billing use cases composing Increment 1 SUNAT core use cases."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from uuid import UUID, uuid4

from solia.application.ports.persistence import (
    CompanyRepositoryPort,
    PersistedReceiptRecord,
    ProductRepositoryPort,
    ReceiptRepositoryPort,
)
from solia.application.ports.security import SecretCipherPort
from solia.application.ports.storage import FileStoragePort
from solia.application.use_cases.issue_receipt import IssueReceiptUseCase
from solia.application.use_cases.reconcile_receipt import ReconcileReceiptUseCase
from solia.domain.catalog import PriceWarning, evaluate_sale_price
from solia.domain.clock import peru_now
from solia.domain.exceptions import (
    DomainValidationError,
    ReceiptAlreadyVoidedError,
    ResourceNotFoundError,
)
from solia.domain.models import (
    DEFAULT_CANCELLATION_REASON,
    Customer,
    DocumentType,
    LineItemInput,
    Receipt,
    create_cancellation_credit_note,
)
from solia.domain.state_machine import ReceiptStatus
from solia.domain.tax_engine import calculate_receipt_totals
from solia.domain.text import normalize_upper

_XML_CONTENT_TYPE = "application/xml"


def _xml_storage_path(receipt: Receipt) -> str:
    return (
        f"{receipt.company.ruc}/{receipt.issue_date:%Y}/{receipt.issue_date:%m}/"
        f"{receipt.sunat_filename}.xml"
    )


def _cdr_storage_path(receipt: Receipt) -> str:
    return (
        f"{receipt.company.ruc}/{receipt.issue_date:%Y}/{receipt.issue_date:%m}/"
        f"R-{receipt.sunat_filename}.xml"
    )


@dataclass(frozen=True)
class EmitLineItemRequest:
    """Line item input for persisted receipt emission with optional catalog product link."""

    description: str
    quantity: Decimal
    unit_price: Decimal
    igv_included: bool = True
    unit_code: str = "NIU"
    product_id: UUID | None = None


@dataclass(frozen=True)
class EmitPersistedReceiptResult:
    """Output of persisting and submitting a Factura, Boleta, or Credit Note to SUNAT."""

    record: PersistedReceiptRecord
    price_warnings: tuple[PriceWarning, ...]
    signed_xml_bytes: bytes
    cdr_xml_bytes: bytes | None = None


class EmitPersistedReceiptUseCase:
    """Allocate correlative, issue to SUNAT, upload XML/CDR, and persist receipt atomically."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        receipt_repo: ReceiptRepositoryPort,
        product_repo: ProductRepositoryPort,
        secret_cipher: SecretCipherPort,
        file_storage: FileStoragePort,
        issue_receipt_use_case: IssueReceiptUseCase,
    ) -> None:
        self._company_repo = company_repo
        self._receipt_repo = receipt_repo
        self._product_repo = product_repo
        self._secret_cipher = secret_cipher
        self._file_storage = file_storage
        self._issue_receipt_use_case = issue_receipt_use_case

    def execute(
        self,
        company_id: UUID,
        document_type: DocumentType,
        series: str,
        customer: Customer,
        items: Sequence[EmitLineItemRequest],
        issue_date: date | None = None,
        issue_time: time | None = None,
    ) -> EmitPersistedReceiptResult:
        """Emit a Factura (01) or Boleta (03), store XML/CDR artifacts, and persist rows."""
        if document_type not in {DocumentType.FACTURA, DocumentType.BOLETA}:
            raise DomainValidationError(
                "EmitPersistedReceiptUseCase only supports FACTURA (01) and BOLETA (03)."
            )

        company = self._company_repo.get_company_by_id(company_id)
        if company is None or not company.is_active:
            raise ResourceNotFoundError(f"Active company {company_id} not found.")

        normalized_customer = replace(
            customer,
            legal_name=normalize_upper(customer.legal_name),
        )
        catalog_company_id = company.effective_catalog_company_id
        warnings: list[PriceWarning] = []
        domain_inputs: list[LineItemInput] = []
        product_ids: list[UUID | None] = []

        for req in items:
            domain_inputs.append(
                LineItemInput(
                    description=normalize_upper(req.description),
                    quantity=req.quantity,
                    unit_price=req.unit_price,
                    igv_included=req.igv_included,
                    unit_code=req.unit_code,
                )
            )
            product_ids.append(req.product_id)
            if req.product_id is not None:
                catalog_item = self._product_repo.get_product_by_id(
                    catalog_company_id,
                    req.product_id,
                )
                if catalog_item is None:
                    raise DomainValidationError(
                        f"Product {req.product_id} does not belong to this company's catalog."
                    )
                warning = evaluate_sale_price(catalog_item, req.unit_price)
                if warning is not None:
                    warnings.append(warning)

        totals = calculate_receipt_totals(domain_inputs)

        now_pe = peru_now()
        effective_date = issue_date or now_pe.date()
        effective_time = issue_time or now_pe.time().replace(microsecond=0)

        # Validate domain invariants (series prefix, Factura RUC, Boleta >= 700 DNI)
        # before allocating a sequential correlative so invalid drafts never burn numbers.
        validated_probe = Receipt(
            document_type=document_type,
            series=series,
            correlative=1,
            issue_date=effective_date,
            issue_time=effective_time,
            company=company.profile,
            customer=normalized_customer,
            totals=totals,
            status=ReceiptStatus.DRAFT,
        )

        correlative = self._company_repo.allocate_next_correlative(
            company_id=company.id,
            document_type=document_type,
            series=series,
        )
        draft_receipt = replace(validated_probe, correlative=correlative)

        # Decrypt secrets exclusively in memory for signing and SOAP authentication.
        pfx_bytes = self._secret_cipher.decrypt_bytes(company.pfx_encrypted)
        pfx_password = self._secret_cipher.decrypt_text(company.pfx_password_encrypted)
        sol_password = self._secret_cipher.decrypt_text(company.sol_password_encrypted)

        issue_result = self._issue_receipt_use_case.execute(
            receipt=draft_receipt,
            pfx_bytes=pfx_bytes,
            pfx_password=pfx_password,
            sol_user=company.sol_user,
            sol_password=sol_password,
            sunat_env=company.sunat_env,
        )

        xml_path = self._file_storage.save_bytes(
            path=_xml_storage_path(issue_result.receipt),
            content=issue_result.signed_xml_bytes,
            content_type=_XML_CONTENT_TYPE,
        )
        cdr_path: str | None = None
        if issue_result.cdr_xml_bytes is not None:
            cdr_path = self._file_storage.save_bytes(
                path=_cdr_storage_path(issue_result.receipt),
                content=issue_result.cdr_xml_bytes,
                content_type=_XML_CONTENT_TYPE,
            )

        persisted = self._receipt_repo.save_receipt(
            PersistedReceiptRecord(
                id=uuid4(),
                company_id=company.id,
                reference_receipt_id=None,
                receipt=issue_result.receipt,
                xml_storage_path=xml_path,
                cdr_storage_path=cdr_path,
                created_at=datetime.now(UTC),
                item_product_ids=tuple(product_ids),
            )
        )
        return EmitPersistedReceiptResult(
            record=persisted,
            price_warnings=tuple(warnings),
            signed_xml_bytes=issue_result.signed_xml_bytes,
            cdr_xml_bytes=issue_result.cdr_xml_bytes,
        )


class VoidPersistedReceiptUseCase:
    """Void an ACCEPTED persisted Factura/Boleta via a linked Credit Note (07, reason 01)."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        receipt_repo: ReceiptRepositoryPort,
        secret_cipher: SecretCipherPort,
        file_storage: FileStoragePort,
        issue_receipt_use_case: IssueReceiptUseCase,
    ) -> None:
        self._company_repo = company_repo
        self._receipt_repo = receipt_repo
        self._secret_cipher = secret_cipher
        self._file_storage = file_storage
        self._issue_receipt_use_case = issue_receipt_use_case

    def execute(
        self,
        original_receipt_id: UUID,
        series: str | None = None,
        reason_description: str = DEFAULT_CANCELLATION_REASON,
        issue_date: date | None = None,
        issue_time: time | None = None,
    ) -> EmitPersistedReceiptResult:
        """Issue and persist a full-cancellation Credit Note for an ACCEPTED receipt."""
        original_record = self._receipt_repo.get_receipt_by_id(original_receipt_id)
        if original_record is None:
            raise ResourceNotFoundError(f"Receipt {original_receipt_id} not found.")

        if self._receipt_repo.has_accepted_credit_note(original_record.id):
            raise ReceiptAlreadyVoidedError(
                f"Receipt {original_record.receipt.document_number} has already been voided "
                "by an ACCEPTED Credit Note."
            )

        company = self._company_repo.get_company_by_id(original_record.company_id)
        if company is None or not company.is_active:
            raise ResourceNotFoundError(f"Active company {original_record.company_id} not found.")

        cn_series = series or (
            "FC01" if original_record.receipt.document_type == DocumentType.FACTURA else "BC01"
        )
        now_pe = peru_now()
        effective_date = issue_date or now_pe.date()
        effective_time = issue_time or now_pe.time().replace(microsecond=0)

        normalized_reason = normalize_upper(reason_description) or DEFAULT_CANCELLATION_REASON

        # Validate cancellation invariants before allocating a correlative.
        probe_cn = create_cancellation_credit_note(
            original=original_record.receipt,
            series=cn_series,
            correlative=1,
            issue_date=effective_date,
            issue_time=effective_time,
            reason_description=normalized_reason,
        )

        correlative = self._company_repo.allocate_next_correlative(
            company_id=company.id,
            document_type=DocumentType.CREDIT_NOTE,
            series=cn_series,
        )
        draft_cn = replace(probe_cn, correlative=correlative)

        pfx_bytes = self._secret_cipher.decrypt_bytes(company.pfx_encrypted)
        pfx_password = self._secret_cipher.decrypt_text(company.pfx_password_encrypted)
        sol_password = self._secret_cipher.decrypt_text(company.sol_password_encrypted)

        issue_result = self._issue_receipt_use_case.execute(
            receipt=draft_cn,
            pfx_bytes=pfx_bytes,
            pfx_password=pfx_password,
            sol_user=company.sol_user,
            sol_password=sol_password,
            sunat_env=company.sunat_env,
        )

        xml_path = self._file_storage.save_bytes(
            path=_xml_storage_path(issue_result.receipt),
            content=issue_result.signed_xml_bytes,
            content_type=_XML_CONTENT_TYPE,
        )
        cdr_path: str | None = None
        if issue_result.cdr_xml_bytes is not None:
            cdr_path = self._file_storage.save_bytes(
                path=_cdr_storage_path(issue_result.receipt),
                content=issue_result.cdr_xml_bytes,
                content_type=_XML_CONTENT_TYPE,
            )

        persisted = self._receipt_repo.save_receipt(
            PersistedReceiptRecord(
                id=uuid4(),
                company_id=company.id,
                reference_receipt_id=original_record.id,
                receipt=issue_result.receipt,
                xml_storage_path=xml_path,
                cdr_storage_path=cdr_path,
                created_at=datetime.now(UTC),
                item_product_ids=original_record.item_product_ids,
            )
        )
        return EmitPersistedReceiptResult(
            record=persisted,
            price_warnings=(),
            signed_xml_bytes=issue_result.signed_xml_bytes,
            cdr_xml_bytes=issue_result.cdr_xml_bytes,
        )


class ReconcilePersistedReceiptUseCase:
    """Reconcile a persisted PENDING_VERIFICATION receipt via SUNAT getStatusCdr."""

    def __init__(
        self,
        company_repo: CompanyRepositoryPort,
        receipt_repo: ReceiptRepositoryPort,
        secret_cipher: SecretCipherPort,
        file_storage: FileStoragePort,
        reconcile_receipt_use_case: ReconcileReceiptUseCase,
    ) -> None:
        self._company_repo = company_repo
        self._receipt_repo = receipt_repo
        self._secret_cipher = secret_cipher
        self._file_storage = file_storage
        self._reconcile_receipt_use_case = reconcile_receipt_use_case

    def execute(self, receipt_id: UUID) -> PersistedReceiptRecord:
        """Query SUNAT getStatusCdr, upload recovered CDR if accepted, and update DB row."""
        record = self._receipt_repo.get_receipt_by_id(receipt_id)
        if record is None:
            raise ResourceNotFoundError(f"Receipt {receipt_id} not found.")

        company = self._company_repo.get_company_by_id(record.company_id)
        if company is None or not company.is_active:
            raise ResourceNotFoundError(f"Active company {record.company_id} not found.")

        sol_password = self._secret_cipher.decrypt_text(company.sol_password_encrypted)
        reconcile_result = self._reconcile_receipt_use_case.execute(
            receipt=record.receipt,
            sol_user=company.sol_user,
            sol_password=sol_password,
            sunat_env=company.sunat_env,
        )

        cdr_path = record.cdr_storage_path
        if (
            reconcile_result.receipt.status == ReceiptStatus.ACCEPTED
            and reconcile_result.cdr_xml_bytes is not None
        ):
            cdr_path = self._file_storage.save_bytes(
                path=_cdr_storage_path(reconcile_result.receipt),
                content=reconcile_result.cdr_xml_bytes,
                content_type=_XML_CONTENT_TYPE,
            )

        updated_record = replace(
            record,
            receipt=reconcile_result.receipt,
            cdr_storage_path=cdr_path,
        )
        return self._receipt_repo.update_receipt(updated_record)
