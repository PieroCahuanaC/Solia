"""Unit tests for Increment 4A production hardening, SUNAT Prod routing, rate limiting & logging."""

import io
import json
import logging
import time
import zipfile
from collections.abc import Sequence
from decimal import Decimal
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient
from zeep.exceptions import Fault

from solia.application.ports.identity import IdentityLookupResult
from solia.application.ports.sunat import (
    SignedXmlResult,
    SunatResponse,
    SunatSubmissionOutcome,
)
from solia.application.use_cases.ai_drafting import DraftReceiptFromTextUseCase
from solia.application.use_cases.company_management import CompanyManagementUseCase
from solia.application.use_cases.identity_lookup import LookupCustomerIdentityUseCase
from solia.application.use_cases.issue_receipt import IssueReceiptUseCase
from solia.application.use_cases.persisted_billing import (
    EmitPersistedReceiptUseCase,
    ReconcilePersistedReceiptUseCase,
    VoidPersistedReceiptUseCase,
)
from solia.application.use_cases.product_catalog import ProductCatalogUseCase
from solia.application.use_cases.reconcile_receipt import ReconcileReceiptUseCase
from solia.domain import (
    AiExtractedIntent,
    CompanyProfile,
    CustomerIdType,
    DocumentType,
    DraftedLineItem,
    Product,
    Receipt,
)
from solia.infrastructure.config import AppSettings, validate_production_settings
from solia.infrastructure.logging import (
    JsonLogFormatter,
    redact_mapping,
    redact_text,
    scrub_url_path,
)
from solia.infrastructure.pdf import FpdfReceiptRenderer
from solia.infrastructure.persistence import (
    Base,
    SqlAlchemyCompanyRepository,
    SqlAlchemyProductRepository,
    SqlAlchemyReceiptRepository,
    create_db_engine,
    create_session_factory,
)
from solia.infrastructure.security import (
    FernetSecretCipher,
    HmacShareTokenService,
    generate_master_key,
)
from solia.infrastructure.storage import InMemoryFileStorage
from solia.infrastructure.sunat.soap_gateway import (
    SUNAT_BETA_SEND_URL,
    SUNAT_PROD_CONSULT_URL,
    SUNAT_PROD_SEND_URL,
    ZeepSunatGateway,
)
from solia.presentation.auth import SupabaseJwtVerifier
from solia.presentation.dependencies import AppContainer
from solia.presentation.main import create_app
from solia.presentation.rate_limit import SlidingWindowRateLimiter

_TEST_JWT_SECRET = "solia-hardening-test-jwt-secret-32-bytes"


def _build_cdr_zip(code: str, description: str, notes: tuple[str, ...] = ()) -> bytes:
    notes_xml = "".join(f"<cbc:Note>{note}</cbc:Note>" for note in notes)
    cdr_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ar:ApplicationResponse '
        'xmlns:ar="urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2" '
        'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
        'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
        f"{notes_xml}"
        "<cac:DocumentResponse><cac:Response>"
        f"<cbc:ResponseCode>{code}</cbc:ResponseCode>"
        f"<cbc:Description>{description}</cbc:Description>"
        "</cac:Response></cac:DocumentResponse>"
        "</ar:ApplicationResponse>"
    ).encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("R-20123456789-01-F001-1.xml", cdr_xml)
    return buffer.getvalue()


class TestProductionConfigValidation:
    """Verify fail-fast startup guards when APP_ENV == 'production'."""

    def test_development_env_skips_strict_production_checks(self) -> None:
        settings = AppSettings(app_env="development")
        validate_production_settings(settings)  # Does not raise

    def test_valid_production_settings_pass(self) -> None:
        settings = AppSettings(
            app_env="production",
            database_url="postgresql+psycopg://user:pass@db.supabase.co:5432/postgres",
            solia_master_key=generate_master_key(),
            supabase_url="https://demo.supabase.co",
            public_base_url="https://solia-api.onrender.com",
            cors_origins=("https://solia.vercel.app",),
        )
        validate_production_settings(settings)

    def test_missing_required_production_vars_raise_clear_error(self) -> None:
        settings = AppSettings(
            app_env="production",
            database_url=None,
            solia_master_key=None,
            supabase_url=None,
            public_base_url="",
            cors_origins=(),
        )
        with pytest.raises(RuntimeError) as exc_info:
            validate_production_settings(settings)

        message = str(exc_info.value)
        assert "DATABASE_URL" in message
        assert "SOLIA_MASTER_KEY" in message
        assert "SUPABASE_URL" in message
        assert "PUBLIC_BASE_URL" in message
        assert "CORS_ORIGINS" in message

    def test_wildcard_cors_rejected_in_production(self) -> None:
        settings = AppSettings(
            app_env="production",
            database_url="postgresql+psycopg://user:pass@db.supabase.co:5432/postgres",
            solia_master_key=generate_master_key(),
            supabase_url="https://demo.supabase.co",
            public_base_url="https://solia-api.onrender.com",
            cors_origins=("https://solia.vercel.app", "*"),
        )
        with pytest.raises(RuntimeError, match="wildcard"):
            validate_production_settings(settings)

    @pytest.mark.parametrize(
        "bad_url",
        ["http://localhost:8000", "http://127.0.0.1:8000", "https://localhost"],
    )
    def test_localhost_public_base_url_rejected_in_production(self, bad_url: str) -> None:
        settings = AppSettings(
            app_env="production",
            database_url="postgresql+psycopg://user:pass@db.supabase.co:5432/postgres",
            solia_master_key=generate_master_key(),
            supabase_url="https://demo.supabase.co",
            public_base_url=bad_url,
            cors_origins=("https://solia.vercel.app",),
        )
        with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL"):
            validate_production_settings(settings)


class TestSunatProdRoutingAndClassification:
    """Verify strict per-company Beta/Prod endpoint selection and SEE CDR code classification."""

    def test_prod_company_never_leaks_to_beta_endpoint(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Even when initialized with a Beta WSDL URL, sunat_env='prod' MUST route to Prod.
        gateway = ZeepSunatGateway(
            wsdl_url="https://e-beta.sunat.gob.pe/ol-ti-itcpfegem-beta/billService?wsdl"
        )
        assert gateway.resolve_send_endpoint("beta") == SUNAT_BETA_SEND_URL
        assert gateway.resolve_send_endpoint("prod") == SUNAT_PROD_SEND_URL
        assert gateway.resolve_consult_endpoint("prod") == SUNAT_PROD_CONSULT_URL

        captured_endpoints: list[str] = []
        fake_service = MagicMock()
        fake_service.sendBill.return_value = _build_cdr_zip("0", "La Factura ha sido aceptada")

        def fake_create_service(**kwargs: object) -> MagicMock:
            captured_endpoints.append(str(kwargs["endpoint_url"]))
            return fake_service

        monkeypatch.setattr(gateway, "_create_service", fake_create_service)

        result = gateway.send_bill(
            filename_base="20123456789-01-F001-1",
            signed_xml_bytes=b"<Invoice/>",
            ruc="20123456789",
            sol_user="SOLIAAPI",
            sol_password="secret",
            sunat_env="prod",
        )

        assert result.outcome == SunatSubmissionOutcome.ACCEPTED
        assert captured_endpoints == [SUNAT_PROD_SEND_URL]

    def test_cdr_4xxx_observation_is_accepted_and_preserves_notes(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        cdr_zip = _build_cdr_zip(
            code="4027",
            description="La Factura numero F001-1, ha sido aceptada con observaciones",
            notes=("El importe total no coincide por redondeo menor",),
        )
        fake_service = MagicMock()
        fake_service.sendBill.return_value = cdr_zip

        gateway = ZeepSunatGateway()
        monkeypatch.setattr(gateway, "_create_service", lambda **kwargs: fake_service)

        result = gateway.send_bill(
            filename_base="20123456789-01-F001-1",
            signed_xml_bytes=b"<Invoice/>",
            ruc="20123456789",
            sol_user="SOLIAAPI",
            sol_password="secret",
            sunat_env="prod",
        )

        assert result.outcome == SunatSubmissionOutcome.ACCEPTED
        assert result.code == "4027"
        assert "4027" in result.description
        assert "redondeo menor" in result.description
        assert result.notes == ("El importe total no coincide por redondeo menor",)
        assert result.cdr_xml_bytes is not None

    def test_cdr_2xxx_business_error_is_rejected(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        cdr_zip = _build_cdr_zip(code="2335", description="El XML no pasa validacion de firma")
        fake_service = MagicMock()
        fake_service.sendBill.return_value = cdr_zip

        gateway = ZeepSunatGateway()
        monkeypatch.setattr(gateway, "_create_service", lambda **kwargs: fake_service)

        result = gateway.send_bill(
            filename_base="20123456789-01-F001-2",
            signed_xml_bytes=b"<Invoice/>",
            ruc="20123456789",
            sol_user="SOLIAAPI",
            sol_password="secret",
            sunat_env="prod",
        )

        assert result.outcome == SunatSubmissionOutcome.REJECTED
        assert result.code == "2335"

    def test_send_bill_0100_to_1999_exception_maps_to_timeout_for_reconciliation(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake_service = MagicMock()
        fake_service.sendBill.side_effect = Fault(
            message="El sistema no puede responder su solicitud. Intente nuevamente",
            code="soap-env:Client.0130",
        )

        gateway = ZeepSunatGateway()
        monkeypatch.setattr(gateway, "_create_service", lambda **kwargs: fake_service)

        result = gateway.send_bill(
            filename_base="20123456789-01-F001-3",
            signed_xml_bytes=b"<Invoice/>",
            ruc="20123456789",
            sol_user="SOLIAAPI",
            sol_password="secret",
            sunat_env="prod",
        )

        assert result.outcome == SunatSubmissionOutcome.TIMEOUT
        assert result.code == "soap-env:Client.0130"


class TestSafeStructuredLogging:
    """Verify structured JSON logs scrub secrets, Bearer tokens, and DB passwords."""

    def test_redacts_secrets_and_bearer_tokens(self) -> None:
        formatter = JsonLogFormatter()
        record = logging.LogRecord(
            name="solia.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Header Bearer super.secret.jwt and postgresql+psycopg://user:s3cr3t@host/db",
            args=(),
            exc_info=None,
        )
        record.structured_fields = {
            "sol_password": "my-sol-password",
            "pfx_bytes": b"RAW-PFX-SECRET",
            "authorization": "Bearer abc.def.ghi",
            "ruc": "20123456789",
        }

        rendered = formatter.format(record)
        parsed = json.loads(rendered)

        assert "super.secret.jwt" not in rendered
        assert "s3cr3t" not in rendered
        assert "my-sol-password" not in rendered
        assert "RAW-PFX-SECRET" not in rendered
        assert "abc.def.ghi" not in rendered
        assert parsed["sol_password"] == "[REDACTED]"
        assert parsed["authorization"] == "[REDACTED]"
        assert parsed["ruc"] == "20123456789"
        assert redact_text("Bearer token123") == "Bearer [REDACTED]"
        assert redact_mapping({"solia_master_key": "k"}) == {"solia_master_key": "[REDACTED]"}
        assert (
            scrub_url_path("/api/v1/public/receipts/eyJ.sig/pdf")
            == "/api/v1/public/receipts/[REDACTED]/pdf"
        )


class _StubRenderer:
    def render(self, receipt: Receipt) -> str:
        return f"<Doc id='{receipt.sunat_filename}'/>"


class _StubSigner:
    def sign(self, xml_str: str, pfx_bytes: bytes, pfx_password: str) -> SignedXmlResult:
        return SignedXmlResult(xml_bytes=xml_str.encode("ISO-8859-1"), digest_value="DIGEST==")


class _StubGateway:
    def send_bill(
        self,
        filename_base: str,
        signed_xml_bytes: bytes,
        ruc: str,
        sol_user: str,
        sol_password: str,
        sunat_env: str = "beta",
    ) -> SunatResponse:
        del filename_base, signed_xml_bytes, ruc, sol_user, sol_password, sunat_env
        return SunatResponse(
            outcome=SunatSubmissionOutcome.ACCEPTED,
            code="0",
            description="OK",
            cdr_xml_bytes=b"<CDR/>",
        )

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
        del ruc, document_type, series, correlative, sol_user, sol_password, sunat_env
        return SunatResponse(outcome=SunatSubmissionOutcome.ACCEPTED, code="0", description="OK")


class _StubIdentity:
    def lookup_dni(self, dni: str) -> IdentityLookupResult | None:
        return IdentityLookupResult(CustomerIdType.DNI, dni, "JUAN PEREZ", source="external_api")

    def lookup_ruc(self, ruc: str) -> IdentityLookupResult | None:
        return None


class _StubAiDrafter:
    def extract_draft(self, prompt_text: str, catalog: Sequence[Product]) -> AiExtractedIntent:
        del prompt_text, catalog
        return AiExtractedIntent(
            document_type=DocumentType.BOLETA,
            items=(
                DraftedLineItem(
                    description="Silla",
                    quantity=Decimal("1"),
                    unit_price=Decimal("55.00"),
                ),
            ),
        )


def test_rate_limiter_enforces_429_and_retry_after_on_protected_endpoints() -> None:
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    company_repo = SqlAlchemyCompanyRepository(session_factory)
    product_repo = SqlAlchemyProductRepository(session_factory)
    receipt_repo = SqlAlchemyReceiptRepository(session_factory)

    master_key = generate_master_key()
    cipher = FernetSecretCipher(master_key)
    share_token_service = HmacShareTokenService(master_key)
    storage = InMemoryFileStorage()
    gateway = _StubGateway()
    issue_uc = IssueReceiptUseCase(_StubRenderer(), _StubSigner(), gateway)
    reconcile_uc = ReconcileReceiptUseCase(gateway)
    identity_lookup_uc = LookupCustomerIdentityUseCase(receipt_repo, _StubIdentity())
    draft_uc = DraftReceiptFromTextUseCase(
        company_repo,
        product_repo,
        _StubAiDrafter(),
        identity_lookup_uc,
    )

    company_uc = CompanyManagementUseCase(company_repo, cipher)
    registered = company_uc.register_company(
        profile=CompanyProfile(
            ruc="20123456789",
            legal_name="SOLIA PROD S.A.C.",
            trade_name="SOLIA",
            ubigeo="150101",
            address="AV. EL SOL 100",
            department="LIMA",
            province="LIMA",
            district="LIMA",
        ),
        sol_user="SOLIAAPI",
        sol_password="secret",
        pfx_bytes=b"FAKE-PFX",
        pfx_password="pfx",
        sunat_env="prod",
    )

    settings = AppSettings(public_base_url="http://testserver")
    container = AppContainer(
        settings=settings,
        jwt_verifier=SupabaseJwtVerifier(jwt_secret=_TEST_JWT_SECRET),
        company_repo=company_repo,
        product_repo=product_repo,
        receipt_repo=receipt_repo,
        secret_cipher=cipher,
        share_token_service=share_token_service,
        file_storage=storage,
        pdf_generator=FpdfReceiptRenderer(),
        company_uc=company_uc,
        catalog_uc=ProductCatalogUseCase(product_repo),
        emit_uc=EmitPersistedReceiptUseCase(
            company_repo, receipt_repo, product_repo, cipher, storage, issue_uc
        ),
        void_uc=VoidPersistedReceiptUseCase(
            company_repo, receipt_repo, cipher, storage, issue_uc
        ),
        reconcile_persisted_uc=ReconcilePersistedReceiptUseCase(
            company_repo, receipt_repo, cipher, storage, reconcile_uc
        ),
        identity_lookup_uc=identity_lookup_uc,
        draft_from_text_uc=draft_uc,
        engine=engine,
    )

    now_sec = 1000.0
    limiter = SlidingWindowRateLimiter(
        clock=lambda: now_sec,
        draft_limit=2,
        identity_limit=2,
        public_pdf_limit=2,
        window_seconds=60.0,
    )
    app = create_app(container=container, settings=settings, rate_limiter=limiter)

    iat = int(time.time())
    token = jwt.encode(
        {"sub": "user-rate-test", "aud": "authenticated", "iat": iat, "exp": iat + 3600},
        _TEST_JWT_SECRET,
        algorithm="HS256",
    )
    headers = {"Authorization": f"Bearer {token}"}
    company_id = str(registered.company.id)

    try:
        with TestClient(app) as client:
            # 1. draft-from-text hits 429 on 3rd request
            for _ in range(2):
                resp = client.post(
                    f"/api/v1/companies/{company_id}/draft-from-text",
                    json={"text": "boleta 1 silla a 55"},
                    headers=headers,
                )
                assert resp.status_code == 200
                assert "X-Request-ID" in resp.headers

            blocked_draft = client.post(
                f"/api/v1/companies/{company_id}/draft-from-text",
                json={"text": "boleta 1 silla a 55"},
                headers=headers,
            )
            assert blocked_draft.status_code == 429
            assert blocked_draft.json()["code"] == "RATE_LIMIT_EXCEEDED"
            assert int(blocked_draft.headers["Retry-After"]) >= 1

            # 2. identity lookup hits 429 on 3rd request
            for _ in range(2):
                id_resp = client.get(
                    f"/api/v1/companies/{company_id}/identity/1/45678912",
                    headers=headers,
                )
                assert id_resp.status_code == 200

            blocked_id = client.get(
                f"/api/v1/companies/{company_id}/identity/1/45678912",
                headers=headers,
            )
            assert blocked_id.status_code == 429
            assert blocked_id.json()["code"] == "RATE_LIMIT_EXCEEDED"
            assert int(blocked_id.headers["Retry-After"]) >= 1

            # 3. public PDF hits 429 on 3rd request per IP (even before token verification)
            for _ in range(2):
                pub_resp = client.get(
                    "/api/v1/public/receipts/invalid-token/pdf",
                    headers={"X-Forwarded-For": "203.0.113.10"},
                )
                assert pub_resp.status_code == 401

            blocked_pub = client.get(
                "/api/v1/public/receipts/invalid-token/pdf",
                headers={"X-Forwarded-For": "203.0.113.10"},
            )
            assert blocked_pub.status_code == 429
            assert blocked_pub.json()["code"] == "RATE_LIMIT_EXCEEDED"
            assert int(blocked_pub.headers["Retry-After"]) >= 1

            # Reset clears buckets cleanly
            limiter.reset()
            after_reset = client.get(
                f"/api/v1/companies/{company_id}/identity/1/45678912",
                headers=headers,
            )
            assert after_reset.status_code == 200
    finally:
        container.close()
