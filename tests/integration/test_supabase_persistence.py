"""Live integration test: Supabase PostgreSQL + Private Storage + SUNAT Beta."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from sqlalchemy import delete

from solia.application.use_cases.company_management import CompanyManagementUseCase
from solia.application.use_cases.issue_receipt import IssueReceiptUseCase
from solia.application.use_cases.persisted_billing import (
    EmitLineItemRequest,
    EmitPersistedReceiptUseCase,
)
from solia.domain import (
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    ReceiptStatus,
)
from solia.infrastructure.config import load_settings
from solia.infrastructure.persistence import (
    CompanyORM,
    ReceiptORM,
    SqlAlchemyCompanyRepository,
    SqlAlchemyProductRepository,
    SqlAlchemyReceiptRepository,
    create_db_engine,
    create_session_factory,
)
from solia.infrastructure.security import FernetSecretCipher
from solia.infrastructure.storage import SupabaseFileStorage
from solia.infrastructure.sunat import (
    JinjaUblXmlRenderer,
    SignXmlSigner,
    ZeepSunatGateway,
)


def _generate_in_memory_self_signed_pfx(password: str) -> bytes:
    """Generate a temporary self-signed RSA-2048 PKCS#12 bundle purely in memory."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "PE"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "SOLIA SUPABASE TEST"),
            x509.NameAttribute(NameOID.COMMON_NAME, "20000000001"),
        ]
    )
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(private_key, hashes.SHA256())
    )
    return pkcs12.serialize_key_and_certificates(
        name=b"solia-beta",
        key=private_key,
        cert=certificate,
        cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(password.encode("utf-8")),
    )


@pytest.mark.integration
def test_supabase_postgresql_concurrency_storage_and_sunat_beta_end_to_end() -> None:
    """Verify UC-03 row-locking, SUNAT Beta Boleta, PostgreSQL persistence, and Storage."""
    settings = load_settings()
    if (
        not settings.has_database_config
        or not settings.has_supabase_storage_config
        or not settings.solia_master_key
    ):
        pytest.skip(
            "Skipping live Supabase integration test: configure DATABASE_URL, SUPABASE_URL, "
            "SUPABASE_SERVICE_ROLE_KEY, and SOLIA_MASTER_KEY in .env."
        )

    assert settings.database_url is not None
    assert settings.supabase_url is not None
    assert settings.supabase_service_role_key is not None
    assert settings.solia_master_key is not None

    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    company_repo = SqlAlchemyCompanyRepository(session_factory)
    product_repo = SqlAlchemyProductRepository(session_factory)
    receipt_repo = SqlAlchemyReceiptRepository(session_factory)
    cipher = FernetSecretCipher(settings.solia_master_key)
    storage = SupabaseFileStorage(
        supabase_url=settings.supabase_url,
        service_role_key=settings.supabase_service_role_key,
        bucket=settings.supabase_storage_bucket,
    )

    test_ruc = "20000000001"
    uploaded_paths: list[str] = []

    def _cleanup_test_company() -> None:
        existing = company_repo.get_company_by_ruc(test_ruc)
        if existing is not None:
            with session_factory() as session, session.begin():
                # Delete Credit Notes referencing original receipts before deleting parent rows
                session.execute(
                    delete(ReceiptORM).where(
                        ReceiptORM.company_id == existing.id,
                        ReceiptORM.reference_receipt_id.is_not(None),
                    )
                )
                session.execute(delete(ReceiptORM).where(ReceiptORM.company_id == existing.id))
                session.execute(delete(CompanyORM).where(CompanyORM.id == existing.id))

    _cleanup_test_company()

    try:
        # 1. Register temporary multi-RUC test company with encrypted in-memory .pfx
        company_uc = CompanyManagementUseCase(company_repo, cipher)
        pfx_password = "solia-beta-temp-pass"
        pfx_bytes = _generate_in_memory_self_signed_pfx(pfx_password)
        registered = company_uc.register_company(
            profile=CompanyProfile(
                ruc=test_ruc,
                legal_name="SOLIA SUPABASE TEST S.A.C.",
                trade_name="SOLIA BETA",
                ubigeo="150101",
                address="AV. JAVIER PRADO ESTE 1234",
                department="LIMA",
                province="LIMA",
                district="LIMA",
            ),
            sol_user="MODDATOS",
            sol_password="moddatos",
            pfx_bytes=pfx_bytes,
            pfx_password=pfx_password,
            sunat_env="beta",
        )
        company_id = registered.company.id

        # 2. UC-03: Concurrent SELECT ... FOR UPDATE correlative allocation on PostgreSQL
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(
                    company_repo.allocate_next_correlative,
                    company_id,
                    DocumentType.FACTURA,
                    "F001",
                )
                for _ in range(2)
            ]
            allocated = sorted(f.result() for f in futures)
        assert allocated == [1, 2], f"Expected sequential [1, 2], got {allocated}"
        print(f"\n[Supabase PostgreSQL UC-03] Concurrent correlatives allocated: {allocated}")

        # 3. Emit a real Boleta (B001) to SUNAT Beta, persist to PostgreSQL & Supabase Storage
        issue_uc = IssueReceiptUseCase(
            xml_renderer=JinjaUblXmlRenderer(),
            xml_signer=SignXmlSigner(),
            sunat_gateway=ZeepSunatGateway(),
        )
        emit_uc = EmitPersistedReceiptUseCase(
            company_repo=company_repo,
            receipt_repo=receipt_repo,
            product_repo=product_repo,
            secret_cipher=cipher,
            file_storage=storage,
            issue_receipt_use_case=issue_uc,
        )

        emitted = emit_uc.execute(
            company_id=company_id,
            document_type=DocumentType.BOLETA,
            series="B001",
            customer=Customer(
                id_type=CustomerIdType.NONE,
                id_number="-",
                legal_name="CLIENTE VARIOS",
            ),
            items=[
                EmitLineItemRequest(
                    description="Mesa de madera",
                    quantity=Decimal("1"),
                    unit_price=Decimal("70.00"),
                    igv_included=True,
                )
            ],
            issue_date=date.today(),
            issue_time=time(13, 0, 0),
        )
        if emitted.record.xml_storage_path:
            uploaded_paths.append(emitted.record.xml_storage_path)
        if emitted.record.cdr_storage_path:
            uploaded_paths.append(emitted.record.cdr_storage_path)

        assert emitted.record.receipt.status == ReceiptStatus.ACCEPTED, (
            f"Expected ACCEPTED, got {emitted.record.receipt.status.value} "
            f"(code={emitted.record.receipt.sunat_code}, "
            f"desc={emitted.record.receipt.sunat_description})"
        )
        assert emitted.record.receipt.sunat_code == "0"
        assert emitted.record.xml_storage_path is not None
        assert emitted.record.cdr_storage_path is not None

        # Verify persisted row in Supabase PostgreSQL
        fetched = receipt_repo.get_receipt_by_id(emitted.record.id)
        assert fetched is not None
        assert fetched.receipt.status == ReceiptStatus.ACCEPTED
        assert fetched.receipt.totals.payable_total == Decimal("70.00")

        # Verify byte-level integrity in private Supabase Storage bucket
        downloaded_xml = storage.read_bytes(emitted.record.xml_storage_path)
        downloaded_cdr = storage.read_bytes(emitted.record.cdr_storage_path)
        assert downloaded_xml == emitted.signed_xml_bytes
        assert downloaded_cdr == emitted.cdr_xml_bytes

        print(
            f"[Supabase + SUNAT Beta] Boleta {emitted.record.receipt.document_number} "
            f"ACCEPTED (Code {emitted.record.receipt.sunat_code}) | "
            f"XML={emitted.record.xml_storage_path} ({len(downloaded_xml)} B) | "
            f"CDR={emitted.record.cdr_storage_path} ({len(downloaded_cdr)} B)"
        )
    finally:
        for obj_path in uploaded_paths:
            storage.delete_bytes(obj_path)
        _cleanup_test_company()
        engine.dispose()
