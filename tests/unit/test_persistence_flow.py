"""Offline end-to-end persistence tests on SQLite in-memory + InMemoryFileStorage."""

from collections.abc import Iterator
from datetime import date, time
from decimal import Decimal

import pytest

from solia.application.ports.sunat import (
    SignedXmlResult,
    SunatResponse,
    SunatSubmissionOutcome,
)
from solia.application.use_cases.company_management import CompanyManagementUseCase
from solia.application.use_cases.issue_receipt import IssueReceiptUseCase
from solia.application.use_cases.persisted_billing import (
    EmitLineItemRequest,
    EmitPersistedReceiptUseCase,
    ReconcilePersistedReceiptUseCase,
    VoidPersistedReceiptUseCase,
)
from solia.application.use_cases.product_catalog import ProductCatalogUseCase
from solia.application.use_cases.reconcile_receipt import ReconcileReceiptUseCase
from solia.domain import (
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    DuplicateResourceError,
    Receipt,
    ReceiptAlreadyVoidedError,
    ReceiptStatus,
)
from solia.infrastructure.persistence import (
    Base,
    SqlAlchemyCompanyRepository,
    SqlAlchemyProductRepository,
    SqlAlchemyReceiptRepository,
    create_db_engine,
    create_session_factory,
)
from solia.infrastructure.security import FernetSecretCipher, generate_master_key
from solia.infrastructure.storage import InMemoryFileStorage


class FakeRenderer:
    def render(self, receipt: Receipt) -> str:
        return f"<Doc id='{receipt.sunat_filename}'/>"


class FakeSigner:
    def sign(self, xml_str: str, pfx_bytes: bytes, pfx_password: str) -> SignedXmlResult:
        assert pfx_bytes == b"FAKE-PFX-CONTENT"
        assert pfx_password == "pfx-pass"
        return SignedXmlResult(
            xml_bytes=xml_str.encode("ISO-8859-1"),
            digest_value="DIGEST-TEST-123==",
        )


class ProgrammableGateway:
    def __init__(self) -> None:
        self.send_response = SunatResponse(
            outcome=SunatSubmissionOutcome.ACCEPTED,
            code="0",
            description="Comprobante aceptado",
            cdr_xml_bytes=b"<ApplicationResponse>CDR-OK</ApplicationResponse>",
        )
        self.consult_response = SunatResponse(
            outcome=SunatSubmissionOutcome.ACCEPTED,
            code="0",
            description="CDR recuperado",
            cdr_xml_bytes=b"<ApplicationResponse>CDR-RECOVERED</ApplicationResponse>",
        )

    def send_bill(
        self,
        filename_base: str,
        signed_xml_bytes: bytes,
        ruc: str,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> SunatResponse:
        del sunat_env
        assert sol_password == "moddatos"
        return self.send_response

    def get_status_cdr(
        self,
        ruc: str,
        document_type: str,
        series: str,
        correlative: int,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> SunatResponse:
        del sunat_env
        assert sol_password == "moddatos"
        return self.consult_response


def _company_profile(ruc: str, name: str) -> CompanyProfile:
    return CompanyProfile(
        ruc=ruc,
        legal_name=name,
        trade_name=name,
        ubigeo="150101",
        address="AV. LARCO 123",
        department="LIMA",
        province="LIMA",
        district="MIRAFLORES",
    )


@pytest.fixture
def wiring() -> Iterator[dict[str, object]]:
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    company_repo = SqlAlchemyCompanyRepository(session_factory)
    product_repo = SqlAlchemyProductRepository(session_factory)
    receipt_repo = SqlAlchemyReceiptRepository(session_factory)
    cipher = FernetSecretCipher(generate_master_key())
    storage = InMemoryFileStorage()
    gateway = ProgrammableGateway()

    issue_uc = IssueReceiptUseCase(FakeRenderer(), FakeSigner(), gateway)
    reconcile_uc = ReconcileReceiptUseCase(gateway)

    try:
        yield {
            "company_repo": company_repo,
            "product_repo": product_repo,
            "receipt_repo": receipt_repo,
            "cipher": cipher,
            "storage": storage,
            "gateway": gateway,
            "company_uc": CompanyManagementUseCase(company_repo, cipher),
            "catalog_uc": ProductCatalogUseCase(product_repo),
            "emit_uc": EmitPersistedReceiptUseCase(
                company_repo, receipt_repo, product_repo, cipher, storage, issue_uc
            ),
            "void_uc": VoidPersistedReceiptUseCase(
                company_repo, receipt_repo, cipher, storage, issue_uc
            ),
            "reconcile_persisted_uc": ReconcilePersistedReceiptUseCase(
                company_repo, receipt_repo, cipher, storage, reconcile_uc
            ),
        }
    finally:
        engine.dispose()


def test_multi_ruc_isolation_and_sequential_numbering(wiring: dict[str, object]) -> None:
    company_uc: CompanyManagementUseCase = wiring["company_uc"]  # type: ignore[assignment]
    catalog_uc: ProductCatalogUseCase = wiring["catalog_uc"]  # type: ignore[assignment]
    emit_uc: EmitPersistedReceiptUseCase = wiring["emit_uc"]  # type: ignore[assignment]
    receipt_repo: SqlAlchemyReceiptRepository = wiring["receipt_repo"]  # type: ignore[assignment]

    reg_a = company_uc.register_company(
        profile=_company_profile("20111111111", "EMPRESA ALFA S.A.C."),
        sol_user="MODDATOS",
        sol_password="moddatos",
        pfx_bytes=b"FAKE-PFX-CONTENT",
        pfx_password="pfx-pass",
    )
    reg_b = company_uc.register_company(
        profile=_company_profile("20222222222", "EMPRESA BETA S.A.C."),
        sol_user="MODDATOS",
        sol_password="moddatos",
        pfx_bytes=b"FAKE-PFX-CONTENT",
        pfx_password="pfx-pass",
    )

    assert len(reg_a.series) == 4
    assert reg_a.company.sol_password_encrypted != "moddatos"
    assert reg_a.company.pfx_encrypted != b"FAKE-PFX-CONTENT"

    # Duplicate RUC is rejected
    with pytest.raises(DuplicateResourceError):
        company_uc.register_company(
            profile=_company_profile("20111111111", "DUPLICADA S.A.C."),
            sol_user="MODDATOS",
            sol_password="moddatos",
            pfx_bytes=b"FAKE-PFX-CONTENT",
            pfx_password="pfx-pass",
        )

    # Tenant-scoped catalog isolation
    catalog_uc.create_product(
        company_id=reg_a.company.id,
        canonical_name="Silla ergonomica",
        suggested_price=Decimal("150.00"),
        min_price=Decimal("130.00"),
    )
    assert len(catalog_uc.search_products(reg_a.company.id, "silla")) == 1
    assert catalog_uc.search_products(reg_b.company.id, "silla") == []

    # Sequential correlatives per RUC
    customer = Customer(CustomerIdType.RUC, "20601234567", "CLIENTE DEMO S.A.C.")
    first = emit_uc.execute(
        company_id=reg_a.company.id,
        document_type=DocumentType.FACTURA,
        series="F001",
        customer=customer,
        items=[EmitLineItemRequest("Silla", Decimal("1"), Decimal("150.00"))],
        issue_date=date(2026, 12, 27),
        issue_time=time(10, 0, 0),
    )
    second = emit_uc.execute(
        company_id=reg_a.company.id,
        document_type=DocumentType.FACTURA,
        series="F001",
        customer=customer,
        items=[EmitLineItemRequest("Mesa", Decimal("1"), Decimal("200.00"))],
        issue_date=date(2026, 12, 27),
        issue_time=time(10, 5, 0),
    )
    first_b = emit_uc.execute(
        company_id=reg_b.company.id,
        document_type=DocumentType.FACTURA,
        series="F001",
        customer=customer,
        items=[EmitLineItemRequest("Laptop", Decimal("1"), Decimal("1000.00"))],
        issue_date=date(2026, 12, 27),
        issue_time=time(10, 10, 0),
    )

    assert first.record.receipt.document_number == "F001-1"
    assert second.record.receipt.document_number == "F001-2"
    assert first_b.record.receipt.document_number == "F001-1"
    assert len(receipt_repo.list_receipts(reg_a.company.id)) == 2
    assert len(receipt_repo.list_receipts(reg_b.company.id)) == 1


def test_negotiated_price_triggers_soft_warning_without_duplicating_catalog(
    wiring: dict[str, object],
) -> None:
    company_uc: CompanyManagementUseCase = wiring["company_uc"]  # type: ignore[assignment]
    catalog_uc: ProductCatalogUseCase = wiring["catalog_uc"]  # type: ignore[assignment]
    emit_uc: EmitPersistedReceiptUseCase = wiring["emit_uc"]  # type: ignore[assignment]
    storage: InMemoryFileStorage = wiring["storage"]  # type: ignore[assignment]

    reg = company_uc.register_company(
        profile=_company_profile("20333333333", "MUEBLERIA SOLIA S.A.C."),
        sol_user="MODDATOS",
        sol_password="moddatos",
        pfx_bytes=b"FAKE-PFX-CONTENT",
        pfx_password="pfx-pass",
    )
    chair = catalog_uc.create_product(
        company_id=reg.company.id,
        canonical_name="Silla ergonomica",
        suggested_price=Decimal("150.00"),
        min_price=Decimal("130.00"),
    )

    # Check price warning helper directly
    warnings = catalog_uc.check_item_prices(reg.company.id, [(chair.id, Decimal("125.00"))])
    assert len(warnings) == 1

    # Emit Boleta at negotiated price below min_price -> non-blocking warning, no duplicate product
    emitted = emit_uc.execute(
        company_id=reg.company.id,
        document_type=DocumentType.BOLETA,
        series="B001",
        customer=Customer(CustomerIdType.NONE, "-", "CLIENTE VARIOS"),
        items=[
            EmitLineItemRequest(
                description="Silla ergonomica",
                quantity=Decimal("1"),
                unit_price=Decimal("125.00"),
                product_id=chair.id,
            )
        ],
        issue_date=date(2026, 12, 27),
        issue_time=time(11, 0, 0),
    )

    assert emitted.record.receipt.status == ReceiptStatus.ACCEPTED
    assert emitted.record.receipt.totals.payable_total == Decimal("125.00")
    assert len(emitted.price_warnings) == 1
    assert emitted.price_warnings[0].offered_price == Decimal("125.00")
    assert len(catalog_uc.list_active_products(reg.company.id)) == 1
    assert emitted.record.xml_storage_path is not None
    assert emitted.record.cdr_storage_path is not None
    assert storage.read_bytes(emitted.record.xml_storage_path) == emitted.signed_xml_bytes
    assert storage.read_bytes(emitted.record.cdr_storage_path) == emitted.cdr_xml_bytes


def test_void_persisted_receipt_and_block_double_voiding(wiring: dict[str, object]) -> None:
    company_uc: CompanyManagementUseCase = wiring["company_uc"]  # type: ignore[assignment]
    emit_uc: EmitPersistedReceiptUseCase = wiring["emit_uc"]  # type: ignore[assignment]
    void_uc: VoidPersistedReceiptUseCase = wiring["void_uc"]  # type: ignore[assignment]

    reg = company_uc.register_company(
        profile=_company_profile("20444444444", "COMERCIAL SOLIA S.A.C."),
        sol_user="MODDATOS",
        sol_password="moddatos",
        pfx_bytes=b"FAKE-PFX-CONTENT",
        pfx_password="pfx-pass",
    )
    emitted = emit_uc.execute(
        company_id=reg.company.id,
        document_type=DocumentType.FACTURA,
        series="F001",
        customer=Customer(CustomerIdType.RUC, "20601234567", "CLIENTE DEMO S.A.C."),
        items=[EmitLineItemRequest("Servicio de diseno", Decimal("1"), Decimal("300.00"))],
        issue_date=date(2026, 12, 27),
        issue_time=time(12, 0, 0),
    )

    voided = void_uc.execute(
        original_receipt_id=emitted.record.id,
        issue_date=date(2026, 12, 27),
        issue_time=time(12, 30, 0),
    )

    assert voided.record.receipt.document_type == DocumentType.CREDIT_NOTE
    assert voided.record.receipt.document_number == "FC01-1"
    assert voided.record.reference_receipt_id == emitted.record.id
    assert voided.record.receipt.status == ReceiptStatus.ACCEPTED

    with pytest.raises(ReceiptAlreadyVoidedError):
        void_uc.execute(original_receipt_id=emitted.record.id)


def test_void_persisted_receipt_normalizes_reason_description_to_uppercase(
    wiring: dict[str, object],
) -> None:
    company_uc: CompanyManagementUseCase = wiring["company_uc"]  # type: ignore[assignment]
    emit_uc: EmitPersistedReceiptUseCase = wiring["emit_uc"]  # type: ignore[assignment]
    void_uc: VoidPersistedReceiptUseCase = wiring["void_uc"]  # type: ignore[assignment]

    reg = company_uc.register_company(
        profile=_company_profile("20444444445", "MUEBLERIA DEMO S.A.C."),
        sol_user="MODDATOS",
        sol_password="moddatos",
        pfx_bytes=b"FAKE-PFX-CONTENT",
        pfx_password="pfx-pass",
    )
    boleta_dni = emit_uc.execute(
        company_id=reg.company.id,
        document_type=DocumentType.BOLETA,
        series="B001",
        customer=Customer(CustomerIdType.DNI, "12345678", "JUAN PEREZ"),
        items=[EmitLineItemRequest("Velador", Decimal("1"), Decimal("120.00"))],
        issue_date=date(2026, 12, 30),
        issue_time=time(10, 0, 0),
    )
    boleta_anon = emit_uc.execute(
        company_id=reg.company.id,
        document_type=DocumentType.BOLETA,
        series="B001",
        customer=Customer(CustomerIdType.NONE, "-", "CLIENTE VARIOS"),
        items=[EmitLineItemRequest("Silla", Decimal("1"), Decimal("60.00"))],
        issue_date=date(2026, 12, 30),
        issue_time=time(10, 5, 0),
    )

    voided_custom = void_uc.execute(
        original_receipt_id=boleta_dni.record.id,
        reason_description="  error en emisión de boleta ñandú  ",
        issue_date=date(2026, 12, 30),
        issue_time=time(10, 15, 0),
    )
    assert voided_custom.record.receipt.document_number == "BC01-1"
    assert (
        voided_custom.record.receipt.credit_note_reason_description
        == "ERROR EN EMISIÓN DE BOLETA ÑANDÚ"
    )

    voided_blank = void_uc.execute(
        original_receipt_id=boleta_anon.record.id,
        reason_description="    ",
        issue_date=date(2026, 12, 30),
        issue_time=time(10, 20, 0),
    )
    assert voided_blank.record.receipt.document_number == "BC01-2"
    assert (
        voided_blank.record.receipt.credit_note_reason_description
        == "ANULACION DE LA OPERACION"
    )


def test_timeout_and_persisted_reconciliation_recovers_cdr(wiring: dict[str, object]) -> None:
    company_uc: CompanyManagementUseCase = wiring["company_uc"]  # type: ignore[assignment]
    emit_uc: EmitPersistedReceiptUseCase = wiring["emit_uc"]  # type: ignore[assignment]
    reconcile_uc: ReconcilePersistedReceiptUseCase = wiring["reconcile_persisted_uc"]  # type: ignore[assignment]
    gateway: ProgrammableGateway = wiring["gateway"]  # type: ignore[assignment]
    storage: InMemoryFileStorage = wiring["storage"]  # type: ignore[assignment]

    reg = company_uc.register_company(
        profile=_company_profile("20555555555", "RESILIENTE S.A.C."),
        sol_user="MODDATOS",
        sol_password="moddatos",
        pfx_bytes=b"FAKE-PFX-CONTENT",
        pfx_password="pfx-pass",
    )

    gateway.send_response = SunatResponse(
        outcome=SunatSubmissionOutcome.TIMEOUT,
        code=None,
        description="Read timed out",
    )
    timed_out = emit_uc.execute(
        company_id=reg.company.id,
        document_type=DocumentType.FACTURA,
        series="F001",
        customer=Customer(CustomerIdType.RUC, "20601234567", "CLIENTE DEMO S.A.C."),
        items=[EmitLineItemRequest("Monitor 27 pulgadas", Decimal("1"), Decimal("850.00"))],
        issue_date=date(2026, 12, 27),
        issue_time=time(14, 0, 0),
    )

    assert timed_out.record.receipt.status == ReceiptStatus.PENDING_VERIFICATION
    assert timed_out.record.cdr_storage_path is None

    reconciled = reconcile_uc.execute(timed_out.record.id)

    assert reconciled.receipt.status == ReceiptStatus.ACCEPTED
    assert reconciled.receipt.sunat_code == "0"
    assert reconciled.cdr_storage_path is not None
    assert storage.read_bytes(reconciled.cdr_storage_path) == (
        b"<ApplicationResponse>CDR-RECOVERED</ApplicationResponse>"
    )
