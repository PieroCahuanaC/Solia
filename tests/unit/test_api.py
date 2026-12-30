"""Comprehensive offline FastAPI TestClient suite covering Increment 2B & 3A endpoints."""

import base64
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlparse

import jwt
import pytest
from fastapi.testclient import TestClient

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
    CustomerIdType,
    DocumentType,
    DraftedLineItem,
    Product,
    Receipt,
)
from solia.infrastructure.config import AppSettings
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
from solia.presentation.auth import SupabaseJwtVerifier
from solia.presentation.dependencies import AppContainer
from solia.presentation.main import create_app

_TEST_JWT_SECRET = "solia-test-jwt-secret-key-at-least-32-bytes"


class FakeRenderer:
    def render(self, receipt: Receipt) -> str:
        return f"<Doc id='{receipt.sunat_filename}'/>"


class FakeSigner:
    def sign(self, xml_str: str, pfx_bytes: bytes, pfx_password: str) -> SignedXmlResult:
        return SignedXmlResult(
            xml_bytes=xml_str.encode("ISO-8859-1"),
            digest_value="API-DIGEST-BASE64==",
        )


class ProgrammableGateway:
    def __init__(self) -> None:
        self.send_response = SunatResponse(
            outcome=SunatSubmissionOutcome.ACCEPTED,
            code="0",
            description="El comprobante ha sido aceptado",
            cdr_xml_bytes=b"<ApplicationResponse>CDR-OK</ApplicationResponse>",
        )
        self.consult_response = SunatResponse(
            outcome=SunatSubmissionOutcome.ACCEPTED,
            code="0",
            description="CDR recuperado via getStatusCdr",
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
        return self.consult_response


class FakeIdentityLookup:
    def lookup_dni(self, dni: str) -> IdentityLookupResult | None:
        if dni == "45678912":
            return IdentityLookupResult(
                id_type=CustomerIdType.DNI,
                id_number=dni,
                legal_name="JUAN PÉREZ GARCÍA",
                source="external_api",
            )
        return None

    def lookup_ruc(self, ruc: str) -> IdentityLookupResult | None:
        if ruc == "20601234567":
            return IdentityLookupResult(
                id_type=CustomerIdType.RUC,
                id_number=ruc,
                legal_name="CLIENTE EXTERNO S.A.C.",
                address="AV. LARCO 456",
                source="external_api",
            )
        return None


class FakeAiDrafter:
    def extract_draft(
        self,
        prompt_text: str,
        catalog: Sequence[Product],
    ) -> AiExtractedIntent:
        del prompt_text
        matched_id = catalog[0].id if catalog else None
        return AiExtractedIntent(
            document_type=DocumentType.BOLETA,
            customer_id_type=CustomerIdType.DNI,
            customer_id_number="45678912",
            customer_name=None,
            items=(
                DraftedLineItem(
                    description="Silla ergonómica",
                    quantity=Decimal("1"),
                    unit_price=Decimal("125.00"),
                    igv_included=True,
                    matched_product_id=matched_id,
                ),
            ),
            whatsapp_phone="987654321",
        )


@dataclass
class ApiTestContext:
    client: TestClient
    gateway: ProgrammableGateway
    container: AppContainer
    auth_headers: dict[str, str]


@pytest.fixture
def api_ctx() -> Iterator[ApiTestContext]:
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
    pdf_generator = FpdfReceiptRenderer()
    gateway = ProgrammableGateway()

    issue_uc = IssueReceiptUseCase(FakeRenderer(), FakeSigner(), gateway)
    reconcile_uc = ReconcileReceiptUseCase(gateway)
    identity_lookup_uc = LookupCustomerIdentityUseCase(receipt_repo, FakeIdentityLookup())
    draft_from_text_uc = DraftReceiptFromTextUseCase(
        company_repo=company_repo,
        product_repo=product_repo,
        ai_drafter=FakeAiDrafter(),
        identity_lookup_uc=identity_lookup_uc,
    )

    settings = AppSettings(
        public_base_url="http://testserver",
        share_link_ttl_seconds=3600,
    )
    container = AppContainer(
        settings=settings,
        jwt_verifier=SupabaseJwtVerifier(jwt_secret=_TEST_JWT_SECRET),
        company_repo=company_repo,
        product_repo=product_repo,
        receipt_repo=receipt_repo,
        secret_cipher=cipher,
        share_token_service=share_token_service,
        file_storage=storage,
        pdf_generator=pdf_generator,
        company_uc=CompanyManagementUseCase(company_repo, cipher),
        catalog_uc=ProductCatalogUseCase(product_repo, company_repo=company_repo),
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
        draft_from_text_uc=draft_from_text_uc,
        engine=engine,
    )

    app = create_app(container=container, settings=settings)
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": "seller-001",
            "email": "seller@solia.pe",
            "role": "authenticated",
            "aud": "authenticated",
            "iat": now,
            "exp": now + 3600,
        },
        _TEST_JWT_SECRET,
        algorithm="HS256",
    )

    try:
        with TestClient(app) as client:
            yield ApiTestContext(
                client=client,
                gateway=gateway,
                container=container,
                auth_headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        container.close()


def _register_company_payload(ruc: str = "20000000001") -> dict[str, object]:
    return {
        "ruc": ruc,
        "legal_name": "SOLIA DEMO S.A.C.",
        "trade_name": "SOLIA",
        "ubigeo": "150101",
        "address": "AV. LARCO 123",
        "department": "LIMA",
        "province": "LIMA",
        "district": "MIRAFLORES",
        "address_type_code": "0000",
        "sunat_env": "beta",
        "sol_user": "MODDATOS",
        "sol_password": "secret-sol-password",
        "pfx_base64": base64.b64encode(b"FAKE-PFX-BYTES").decode("ascii"),
        "pfx_password": "secret-pfx-password",
    }


def test_health_and_unauthenticated_protection(api_ctx: ApiTestContext) -> None:
    health = api_ctx.client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "service": "solia"}

    assert api_ctx.client.get("/api/v1/companies").status_code == 401
    assert (
        api_ctx.client.post("/api/v1/companies", json=_register_company_payload()).status_code
        == 401
    )


def test_full_multi_ruc_catalog_emission_pdf_share_and_void_flow(
    api_ctx: ApiTestContext,
) -> None:
    client = api_ctx.client
    headers = api_ctx.auth_headers

    # 1. Register company -> 201 and ZERO secret fields leaked
    reg_resp = client.post("/api/v1/companies", json=_register_company_payload(), headers=headers)
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    company_data = reg_data["company"]
    company_id = company_data["id"]

    for forbidden_key in (
        "sol_password",
        "sol_password_encrypted",
        "pfx_base64",
        "pfx_encrypted",
        "pfx_password",
        "pfx_password_encrypted",
    ):
        assert forbidden_key not in company_data
    assert "secret-sol-password" not in reg_resp.text
    assert "secret-pfx-password" not in reg_resp.text
    assert len(reg_data["series"]) == 4

    # 2. List companies & series
    assert len(client.get("/api/v1/companies", headers=headers).json()) == 1
    series_resp = client.get(f"/api/v1/companies/{company_id}/series", headers=headers)
    assert series_resp.status_code == 200
    assert {s["series"] for s in series_resp.json()} == {"F001", "B001", "FC01", "BC01"}

    # 3. Create, search, and PATCH catalog product
    prod_resp = client.post(
        f"/api/v1/companies/{company_id}/products",
        json={
            "canonical_name": "Silla ergonómica",
            "category": "Oficina",
            "suggested_price": "150.00",
            "min_price": "130.00",
        },
        headers=headers,
    )
    assert prod_resp.status_code == 201
    product_id = prod_resp.json()["id"]

    search_resp = client.get(
        f"/api/v1/companies/{company_id}/products",
        params={"q": "silla"},
        headers=headers,
    )
    assert search_resp.status_code == 200
    assert len(search_resp.json()) == 1

    patch_resp = client.patch(
        f"/api/v1/companies/{company_id}/products/{product_id}",
        json={"suggested_price": "160.00"},
        headers=headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["suggested_price"] == "160.00"
    assert patch_resp.json()["min_price"] == "130.00"

    # 4. Emit Boleta at negotiated price below min_price -> soft warning, no catalog duplication
    emit_resp = client.post(
        f"/api/v1/companies/{company_id}/receipts",
        json={
            "document_type": "03",
            "series": "B001",
            "customer": {
                "id_type": "-",
                "id_number": "-",
                "legal_name": "CLIENTE VARIOS",
            },
            "items": [
                {
                    "description": "Silla ergonómica",
                    "quantity": "1",
                    "unit_price": "125.00",
                    "igv_included": True,
                    "product_id": product_id,
                }
            ],
        },
        headers=headers,
    )
    assert emit_resp.status_code == 201
    emit_data = emit_resp.json()
    receipt_id = emit_data["receipt"]["id"]
    assert emit_data["receipt"]["status"] == "ACCEPTED"
    assert emit_data["receipt"]["payable_total"] == "125.00"
    assert emit_data["receipt"]["pdf_available"] is True
    assert len(emit_data["warnings"]) == 1
    assert emit_data["warnings"][0]["offered_price"] == "125.00"
    assert len(client.get(f"/api/v1/companies/{company_id}/products", headers=headers).json()) == 1

    # 5. Download default (A4) & explicit 80mm PDFs, XML, and CDR + CORS exposed header
    pdf_default = client.get(
        f"/api/v1/receipts/{receipt_id}/pdf",
        headers={**headers, "Origin": "http://localhost:5173"},
    )
    assert pdf_default.status_code == 200
    assert pdf_default.headers["content-type"] == "application/pdf"
    assert (
        pdf_default.headers["content-disposition"]
        == 'attachment; filename="Boleta-20000000001-B001-1.pdf"'
    )
    assert "Content-Disposition" in pdf_default.headers.get("access-control-expose-headers", "")
    assert pdf_default.content.startswith(b"%PDF-")

    pdf_80 = client.get(
        f"/api/v1/receipts/{receipt_id}/pdf", params={"format": "80mm"}, headers=headers
    )
    assert pdf_80.status_code == 200
    assert (
        pdf_80.headers["content-disposition"]
        == 'attachment; filename="Boleta-20000000001-B001-1.pdf"'
    )
    assert pdf_80.content.startswith(b"%PDF-")

    xml_resp = client.get(f"/api/v1/receipts/{receipt_id}/xml", headers=headers)
    assert xml_resp.status_code == 200
    assert b"<Doc id='20000000001-03-B001-1'/>" in xml_resp.content

    cdr_resp = client.get(f"/api/v1/receipts/{receipt_id}/cdr", headers=headers)
    assert cdr_resp.status_code == 200
    assert cdr_resp.content == b"<ApplicationResponse>CDR-OK</ApplicationResponse>"

    # 6. Create temporary signed share link (defaults to A4) + download public PDF WITHOUT auth
    share_resp = client.post(
        f"/api/v1/receipts/{receipt_id}/share-link",
        json={"whatsapp_phone": "987654321"},
        headers=headers,
    )
    assert share_resp.status_code == 200
    share_data = share_resp.json()
    assert share_data["wa_me_url"].startswith("https://wa.me/51987654321?text=")

    public_path = urlparse(share_data["pdf_url"]).path
    public_pdf = client.get(public_path)
    assert public_pdf.status_code == 200
    assert (
        public_pdf.headers["content-disposition"]
        == 'attachment; filename="Boleta-20000000001-B001-1.pdf"'
    )
    assert public_pdf.content.startswith(b"%PDF-")

    assert client.get("/api/v1/public/receipts/tampered.token/pdf").status_code == 401

    # 7. Void receipt via Credit Note (07) and verify second void returns 409
    void_resp = client.post(f"/api/v1/receipts/{receipt_id}/void", headers=headers)
    assert void_resp.status_code == 201
    credit_note_id = void_resp.json()["id"]
    assert void_resp.json()["document_type"] == "07"
    assert void_resp.json()["document_number"] == "BC01-1"
    assert void_resp.json()["reference_receipt_id"] == receipt_id

    cn_pdf = client.get(f"/api/v1/receipts/{credit_note_id}/pdf", headers=headers)
    assert cn_pdf.status_code == 200
    assert (
        cn_pdf.headers["content-disposition"]
        == 'attachment; filename="NotaCredito-20000000001-BC01-1.pdf"'
    )

    detail_resp = client.get(f"/api/v1/receipts/{receipt_id}", headers=headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["is_voided"] is True

    second_void = client.post(f"/api/v1/receipts/{receipt_id}/void", headers=headers)
    assert second_void.status_code == 409
    assert second_void.json()["code"] == "RECEIPT_ALREADY_VOIDED"

    filtered = client.get(
        f"/api/v1/companies/{company_id}/receipts",
        params={"document_type": "07", "status": "ACCEPTED"},
        headers=headers,
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1


def test_hitl_ai_draft_and_identity_lookup_endpoints(api_ctx: ApiTestContext) -> None:
    client = api_ctx.client
    headers = api_ctx.auth_headers

    reg_resp = client.post(
        "/api/v1/companies",
        json=_register_company_payload(ruc="20888888888"),
        headers=headers,
    )
    company_id = reg_resp.json()["company"]["id"]

    client.post(
        f"/api/v1/companies/{company_id}/products",
        json={
            "canonical_name": "Silla ergonómica",
            "suggested_price": "150.00",
            "min_price": "130.00",
        },
        headers=headers,
    )

    # 1. Identity lookup (external API hit + graceful miss)
    found_resp = client.get(
        f"/api/v1/companies/{company_id}/identity/1/45678912",
        headers=headers,
    )
    assert found_resp.status_code == 200
    assert found_resp.json()["found"] is True
    assert found_resp.json()["legal_name"] == "JUAN PÉREZ GARCÍA"
    assert found_resp.json()["source"] == "external_api"

    miss_resp = client.get(
        f"/api/v1/companies/{company_id}/identity/1/99999999",
        headers=headers,
    )
    assert miss_resp.status_code == 200
    assert miss_resp.json()["found"] is False

    # 2. HITL AI draft-from-text: computes deterministic Decimal totals, ZERO receipts created
    draft_resp = client.post(
        f"/api/v1/companies/{company_id}/draft-from-text",
        json={"text": "boleta DNI 45678912 por 1 silla a 125 soles"},
        headers=headers,
    )
    assert draft_resp.status_code == 200
    draft_data = draft_resp.json()
    assert draft_data["document_type"] == "03"
    assert draft_data["suggested_series"] == "B001"
    assert draft_data["customer"]["legal_name"] == "JUAN PÉREZ GARCÍA"
    assert draft_data["totals"]["payable_total"] == "125.00"
    assert len(draft_data["price_warnings"]) == 1
    assert draft_data["ready_to_emit"] is True
    assert client.get(f"/api/v1/companies/{company_id}/receipts", headers=headers).json() == []

    # 3. Returns 503 cleanly when no LLM provider is configured
    api_ctx.container.draft_from_text_uc = None
    unconfigured_resp = client.post(
        f"/api/v1/companies/{company_id}/draft-from-text",
        json={"text": "boleta 1 silla a 150"},
        headers=headers,
    )
    assert unconfigured_resp.status_code == 503


def test_timeout_blocks_pdf_until_reconciliation_succeeds(api_ctx: ApiTestContext) -> None:
    client = api_ctx.client
    headers = api_ctx.auth_headers

    reg_resp = client.post(
        "/api/v1/companies",
        json=_register_company_payload(ruc="20999999999"),
        headers=headers,
    )
    company_id = reg_resp.json()["company"]["id"]

    api_ctx.gateway.send_response = SunatResponse(
        outcome=SunatSubmissionOutcome.TIMEOUT,
        code=None,
        description="Read timed out",
    )
    emit_resp = client.post(
        f"/api/v1/companies/{company_id}/receipts",
        json={
            "document_type": "01",
            "series": "F001",
            "customer": {
                "id_type": "6",
                "id_number": "20601234567",
                "legal_name": "CLIENTE TIMEOUT S.A.C.",
            },
            "items": [
                {
                    "description": "Monitor 27 pulgadas",
                    "quantity": "1",
                    "unit_price": "850.00",
                    "igv_included": True,
                }
            ],
        },
        headers=headers,
    )
    assert emit_resp.status_code == 201
    receipt_id = emit_resp.json()["receipt"]["id"]
    assert emit_resp.json()["receipt"]["status"] == "PENDING_VERIFICATION"
    assert emit_resp.json()["receipt"]["pdf_available"] is False

    blocked_pdf = client.get(f"/api/v1/receipts/{receipt_id}/pdf", headers=headers)
    assert blocked_pdf.status_code == 409
    assert blocked_pdf.json()["code"] == "PDF_GENERATION_NOT_ALLOWED"

    blocked_share = client.post(f"/api/v1/receipts/{receipt_id}/share-link", headers=headers)
    assert blocked_share.status_code == 409
    assert blocked_share.json()["code"] == "PDF_GENERATION_NOT_ALLOWED"

    missing_cdr = client.get(f"/api/v1/receipts/{receipt_id}/cdr", headers=headers)
    assert missing_cdr.status_code == 404

    rec_resp = client.post(f"/api/v1/receipts/{receipt_id}/reconcile", headers=headers)
    assert rec_resp.status_code == 200
    assert rec_resp.json()["status"] == "ACCEPTED"
    assert rec_resp.json()["pdf_available"] is True

    unlocked_pdf = client.get(f"/api/v1/receipts/{receipt_id}/pdf", headers=headers)
    assert unlocked_pdf.status_code == 200
    assert (
        unlocked_pdf.headers["content-disposition"]
        == 'attachment; filename="Factura-20999999999-F001-1.pdf"'
    )
    assert unlocked_pdf.content.startswith(b"%PDF-")

    recovered_cdr = client.get(f"/api/v1/receipts/{receipt_id}/cdr", headers=headers)
    assert recovered_cdr.status_code == 200
    assert recovered_cdr.content == b"<ApplicationResponse>CDR-RECOVERED</ApplicationResponse>"


def test_inactive_beta_company_is_hidden_and_blocked_across_endpoints(
    api_ctx: ApiTestContext,
) -> None:
    from uuid import UUID

    client = api_ctx.client
    headers = api_ctx.auth_headers

    prod_hyca = {
        **_register_company_payload(ruc="20601111111"),
        "trade_name": "INVERSIONES HYCA",
        "sunat_env": "prod",
    }
    prod_piero = {
        **_register_company_payload(ruc="20602222222"),
        "trade_name": "INVERSIONES PIERO H & C E.I.R.L.",
        "sunat_env": "prod",
    }
    beta_demo = {
        **_register_company_payload(ruc="20000000001"),
        "trade_name": "COMERCIAL PIERO (BETA)",
        "sunat_env": "beta",
    }

    hyca_id = client.post("/api/v1/companies", json=prod_hyca, headers=headers).json()["company"][
        "id"
    ]
    piero_id = client.post("/api/v1/companies", json=prod_piero, headers=headers).json()["company"][
        "id"
    ]
    beta_id = client.post("/api/v1/companies", json=beta_demo, headers=headers).json()["company"][
        "id"
    ]

    # Deactivate Beta company cleanly (reversible)
    api_ctx.container.company_uc.set_company_active(UUID(beta_id), False)

    # 1. GET /api/v1/companies exposes ONLY the 2 active production companies
    listed = client.get("/api/v1/companies", headers=headers)
    assert listed.status_code == 200
    listed_ids = {row["id"] for row in listed.json()}
    assert listed_ids == {hyca_id, piero_id}
    assert beta_id not in listed_ids

    # 2. All operations against the deactivated Beta company return 404
    emit_payload = {
        "document_type": "03",
        "series": "B001",
        "customer": {"id_type": "-", "id_number": "-", "legal_name": "CLIENTE VARIOS"},
        "items": [{"description": "SILLA", "quantity": "1", "unit_price": "50.00"}],
    }
    assert (
        client.post(
            f"/api/v1/companies/{beta_id}/receipts", json=emit_payload, headers=headers
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/companies/{beta_id}/series", headers=headers).status_code == 404
    assert client.get(f"/api/v1/companies/{beta_id}/products", headers=headers).status_code == 404
    assert (
        client.post(
            f"/api/v1/companies/{beta_id}/products",
            json={"canonical_name": "SILLA", "suggested_price": "50.00"},
            headers=headers,
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/companies/{beta_id}/receipts", headers=headers).status_code == 404
    assert (
        client.get(f"/api/v1/companies/{beta_id}/identity/1/45678912", headers=headers).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/companies/{beta_id}/draft-from-text",
            json={"text": "boleta 1 silla a 50"},
            headers=headers,
        ).status_code
        == 404
    )

    # 3. Active production company still emits cleanly
    prod_emit = client.post(
        f"/api/v1/companies/{hyca_id}/receipts", json=emit_payload, headers=headers
    )
    assert prod_emit.status_code == 201

    # 4. Reactivating Beta restores it cleanly without data loss
    api_ctx.container.company_uc.set_company_active(UUID(beta_id), True)
    listed_again = client.get("/api/v1/companies", headers=headers)
    assert {row["id"] for row in listed_again.json()} == {hyca_id, piero_id, beta_id}
