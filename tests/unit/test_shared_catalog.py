"""Unit & API tests for delegated shared product catalog across multi-RUC companies."""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from solia.application.ports.identity import IdentityLookupResult
from solia.application.ports.persistence import CompanyRecord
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
    DocumentType,
    DomainValidationError,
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

_TEST_JWT_SECRET = "solia-shared-catalog-test-secret-32-bytes"
_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_import_catalog_script() -> ModuleType:
    path = _SCRIPTS_DIR / "import_catalog.py"
    spec = importlib.util.spec_from_file_location("import_catalog_shared_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["import_catalog_shared_test"] = module
    spec.loader.exec_module(module)
    return module


class _FakeRenderer:
    def render(self, receipt: Receipt) -> str:
        return f"<Doc id='{receipt.sunat_filename}'/>"


class _FakeSigner:
    def sign(self, xml_str: str, pfx_bytes: bytes, pfx_password: str) -> SignedXmlResult:
        del pfx_bytes, pfx_password
        return SignedXmlResult(xml_bytes=xml_str.encode("ISO-8859-1"), digest_value="SHARED-DIG==")


class _FakeGateway:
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
            description="Aceptado",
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


class _FakeIdentity:
    def lookup_dni(self, dni: str) -> IdentityLookupResult | None:
        del dni
        return None

    def lookup_ruc(self, ruc: str) -> IdentityLookupResult | None:
        del ruc
        return None


class _CatalogRecordingAiDrafter:
    def __init__(self) -> None:
        self.last_catalog: list[Product] = []

    def extract_draft(
        self,
        prompt_text: str,
        catalog: Sequence[Product],
    ) -> AiExtractedIntent:
        del prompt_text
        self.last_catalog = list(catalog)
        first = catalog[0] if catalog else None
        return AiExtractedIntent(
            document_type=DocumentType.BOLETA,
            items=(
                DraftedLineItem(
                    description=first.canonical_name if first else "SILLA",
                    quantity=Decimal("1"),
                    unit_price=Decimal("40.00"),
                    igv_included=True,
                    matched_product_id=first.id if first else None,
                ),
            ),
        )


@dataclass
class _SharedCatalogCtx:
    client: TestClient
    container: AppContainer
    ai_drafter: _CatalogRecordingAiDrafter
    headers: dict[str, str]


@pytest.fixture
def ctx() -> Iterator[_SharedCatalogCtx]:
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    company_repo = SqlAlchemyCompanyRepository(session_factory)
    product_repo = SqlAlchemyProductRepository(session_factory)
    receipt_repo = SqlAlchemyReceiptRepository(session_factory)

    master_key = generate_master_key()
    cipher = FernetSecretCipher(master_key)
    storage = InMemoryFileStorage()
    gateway = _FakeGateway()
    ai_drafter = _CatalogRecordingAiDrafter()

    issue_uc = IssueReceiptUseCase(_FakeRenderer(), _FakeSigner(), gateway)
    reconcile_uc = ReconcileReceiptUseCase(gateway)
    identity_lookup_uc = LookupCustomerIdentityUseCase(receipt_repo, _FakeIdentity())
    draft_uc = DraftReceiptFromTextUseCase(
        company_repo,
        product_repo,
        ai_drafter,
        identity_lookup_uc,
    )

    settings = AppSettings(public_base_url="http://testserver")
    container = AppContainer(
        settings=settings,
        jwt_verifier=SupabaseJwtVerifier(jwt_secret=_TEST_JWT_SECRET),
        company_repo=company_repo,
        product_repo=product_repo,
        receipt_repo=receipt_repo,
        secret_cipher=cipher,
        share_token_service=HmacShareTokenService(master_key),
        file_storage=storage,
        pdf_generator=FpdfReceiptRenderer(),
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
        draft_from_text_uc=draft_uc,
        engine=engine,
    )

    app = create_app(container=container, settings=settings)
    now = int(time.time())
    token = jwt.encode(
        {"sub": "store-user", "aud": "authenticated", "iat": now, "exp": now + 3600},
        _TEST_JWT_SECRET,
        algorithm="HS256",
    )

    try:
        with TestClient(app) as client:
            yield _SharedCatalogCtx(
                client=client,
                container=container,
                ai_drafter=ai_drafter,
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        container.close()


def _company_payload(
    *,
    ruc: str,
    trade_name: str,
    sunat_env: str = "prod",
    catalog_company_id: str | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "ruc": ruc,
        "legal_name": f"{trade_name} S.A.C.",
        "trade_name": trade_name,
        "ubigeo": "150142",
        "address": "AV. EL SOL 1450",
        "department": "LIMA",
        "province": "LIMA",
        "district": "VILLA EL SALVADOR",
        "address_type_code": "0000",
        "sunat_env": sunat_env,
        "sol_user": "SOLIAAPI",
        "sol_password": "secret",
        "pfx_base64": base64.b64encode(b"FAKE-PFX").decode("ascii"),
        "pfx_password": "pfx",
    }
    if catalog_company_id is not None:
        payload["catalog_company_id"] = catalog_company_id
    return payload


def test_shared_catalog_reflects_immediately_between_a_and_b_while_isolating_beta_c(
    ctx: _SharedCatalogCtx,
) -> None:
    client = ctx.client
    headers = ctx.headers

    # Register Company A (HYCA, catalog owner), Company B (PIERO, delegates to A),
    # and Company C (Beta, isolated catalog_company_id=None).
    resp_a = client.post(
        "/api/v1/companies",
        json=_company_payload(ruc="20111111111", trade_name="HYCA", sunat_env="prod"),
        headers=headers,
    )
    assert resp_a.status_code == 201
    company_a_id = resp_a.json()["company"]["id"]
    assert resp_a.json()["company"]["catalog_company_id"] is None

    resp_b = client.post(
        "/api/v1/companies",
        json=_company_payload(
            ruc="20222222222",
            trade_name="PIERO EIRL",
            sunat_env="prod",
            catalog_company_id=company_a_id,
        ),
        headers=headers,
    )
    assert resp_b.status_code == 201
    company_b_id = resp_b.json()["company"]["id"]
    assert resp_b.json()["company"]["catalog_company_id"] == company_a_id

    resp_c = client.post(
        "/api/v1/companies",
        json=_company_payload(ruc="20000000001", trade_name="BETA TEST", sunat_env="beta"),
        headers=headers,
    )
    assert resp_c.status_code == 201
    company_c_id = resp_c.json()["company"]["id"]

    # 1. Create product from A -> immediately visible from B, invisible from Beta C
    p_from_a = client.post(
        f"/api/v1/companies/{company_a_id}/products",
        json={
            "canonical_name": "SILLA DE METAL",
            "category": "Sillas",
            "suggested_price": "55.00",
            "min_price": "48.00",
        },
        headers=headers,
    )
    assert p_from_a.status_code == 201
    product_a_id = p_from_a.json()["id"]

    list_b = client.get(f"/api/v1/companies/{company_b_id}/products", headers=headers)
    assert list_b.status_code == 200
    assert [p["canonical_name"] for p in list_b.json()] == ["SILLA DE METAL"]

    search_b = client.get(
        f"/api/v1/companies/{company_b_id}/products",
        params={"q": "silla"},
        headers=headers,
    )
    assert len(search_b.json()) == 1

    list_c = client.get(f"/api/v1/companies/{company_c_id}/products", headers=headers)
    assert list_c.status_code == 200
    assert list_c.json() == []

    # 2. Create product from B -> immediately visible from A, invisible from C
    p_from_b = client.post(
        f"/api/v1/companies/{company_b_id}/products",
        json={
            "canonical_name": "CÓMODA DE MELAMINA 1.20M",
            "category": "Dormitorio",
            "suggested_price": "360.00",
            "min_price": "320.00",
        },
        headers=headers,
    )
    assert p_from_b.status_code == 201
    assert p_from_b.json()["company_id"] == company_a_id

    list_a = client.get(f"/api/v1/companies/{company_a_id}/products", headers=headers)
    assert {p["canonical_name"] for p in list_a.json()} == {
        "SILLA DE METAL",
        "CÓMODA DE MELAMINA 1.20M",
    }
    assert client.get(f"/api/v1/companies/{company_c_id}/products", headers=headers).json() == []

    # 3. Edit product from B -> reflected immediately in A; C cannot edit it (404)
    patch_from_b = client.patch(
        f"/api/v1/companies/{company_b_id}/products/{product_a_id}",
        json={"suggested_price": "60.00"},
        headers=headers,
    )
    assert patch_from_b.status_code == 200
    assert patch_from_b.json()["suggested_price"] == "60.00"

    rechecked_a = {
        p["id"]: p
        for p in client.get(f"/api/v1/companies/{company_a_id}/products", headers=headers).json()
    }
    assert rechecked_a[product_a_id]["suggested_price"] == "60.00"

    blocked_c_patch = client.patch(
        f"/api/v1/companies/{company_c_id}/products/{product_a_id}",
        json={"suggested_price": "999.00"},
        headers=headers,
    )
    assert blocked_c_patch.status_code == 404

    # 4. AI drafting for B reads A's shared catalog and emits soft min_price warning
    draft_b = client.post(
        f"/api/v1/companies/{company_b_id}/draft-from-text",
        json={"text": "boleta 1 silla a 40 soles"},
        headers=headers,
    )
    assert draft_b.status_code == 200
    assert len(ctx.ai_drafter.last_catalog) == 2
    assert len(draft_b.json()["price_warnings"]) == 1

    # 5. Emission from B accepts shared product_id from A, computes min_price warning,
    #    keeps receipts/correlatives strictly isolated from A, and rejects Beta C products.
    p_beta = client.post(
        f"/api/v1/companies/{company_c_id}/products",
        json={"canonical_name": "PRODUCTO BETA", "suggested_price": "50.00"},
        headers=headers,
    )
    beta_product_id = p_beta.json()["id"]

    emit_b = client.post(
        f"/api/v1/companies/{company_b_id}/receipts",
        json={
            "document_type": "03",
            "series": "B001",
            "customer": {"id_type": "-", "id_number": "-", "legal_name": "CLIENTE VARIOS"},
            "items": [
                {
                    "description": "SILLA DE METAL",
                    "quantity": "1",
                    "unit_price": "45.00",
                    "product_id": product_a_id,
                }
            ],
        },
        headers=headers,
    )
    assert emit_b.status_code == 201
    assert emit_b.json()["receipt"]["company_id"] == company_b_id
    assert emit_b.json()["receipt"]["document_number"] == "B001-1"
    assert len(emit_b.json()["warnings"]) == 1

    # Receipts stay 100% isolated per company
    receipts_a = client.get(f"/api/v1/companies/{company_a_id}/receipts", headers=headers).json()
    receipts_b = client.get(f"/api/v1/companies/{company_b_id}/receipts", headers=headers).json()
    assert receipts_a == []
    assert len(receipts_b) == 1

    # B cannot reference a product belonging to Beta C
    emit_cross_tenant = client.post(
        f"/api/v1/companies/{company_b_id}/receipts",
        json={
            "document_type": "03",
            "series": "B001",
            "customer": {"id_type": "-", "id_number": "-", "legal_name": "CLIENTE VARIOS"},
            "items": [
                {
                    "description": "PRODUCTO BETA",
                    "quantity": "1",
                    "unit_price": "50.00",
                    "product_id": beta_product_id,
                }
            ],
        },
        headers=headers,
    )
    assert emit_cross_tenant.status_code == 422

    # 6. scripts/import_catalog.py resolves B -> A shared catalog and reports delegation
    import_mod = _load_import_catalog_script()
    rows = import_mod.parse_catalog_json(
        json.dumps(
            [
                {
                    "canonical_name": "VELADOR DE MELAMINA",
                    "category": "Dormitorio",
                    "suggested_price": "120.00",
                    "min_price": "100.00",
                }
            ]
        )
    )
    summary = import_mod.import_catalog(
        company_repo=ctx.container.company_repo,
        catalog_uc=ctx.container.catalog_uc,
        ruc="20222222222",
        rows=rows,
    )
    assert summary.created == 1
    assert summary.delegated_to_ruc == "20111111111"
    assert summary.delegated_to_trade_name == "HYCA"
    products_a = client.get(f"/api/v1/companies/{company_a_id}/products", headers=headers).json()
    products_c = client.get(f"/api/v1/companies/{company_c_id}/products", headers=headers).json()
    assert len(products_a) == 3
    assert len(products_c) == 1


def test_prevents_self_and_circular_catalog_delegation(ctx: _SharedCatalogCtx) -> None:
    company_uc = ctx.container.company_uc
    profile_a = CompanyProfile(
        ruc="20333333333",
        legal_name="EMPRESA A S.A.C.",
        trade_name="A",
        ubigeo="150101",
        address="AV. A 100",
        department="LIMA",
        province="LIMA",
        district="LIMA",
    )
    profile_b = CompanyProfile(
        ruc="20444444444",
        legal_name="EMPRESA B S.A.C.",
        trade_name="B",
        ubigeo="150101",
        address="AV. B 200",
        department="LIMA",
        province="LIMA",
        district="LIMA",
    )

    # Direct self-reference blocked at CompanyRecord construction
    self_id = uuid4()
    with pytest.raises(DomainValidationError, match="delegate its catalog to itself"):
        CompanyRecord(
            id=self_id,
            profile=profile_a,
            sunat_env="prod",
            sol_user="USER",
            sol_password_encrypted="enc",
            pfx_encrypted=b"enc",
            pfx_password_encrypted="enc",
            catalog_company_id=self_id,
        )

    reg_a = company_uc.register_company(
        profile=profile_a,
        sol_user="USERA",
        sol_password="secret",
        pfx_bytes=b"PFX",
        pfx_password="pfx",
        sunat_env="prod",
    )
    reg_b = company_uc.register_company(
        profile=profile_b,
        sol_user="USERB",
        sol_password="secret",
        pfx_bytes=b"PFX",
        pfx_password="pfx",
        sunat_env="prod",
        catalog_company_id=reg_a.company.id,
    )

    assert reg_a.company.effective_catalog_company_id == reg_a.company.id
    assert reg_b.company.effective_catalog_company_id == reg_a.company.id

    # Direct self-delegation via set_catalog_company is rejected
    with pytest.raises(DomainValidationError, match="delegate its catalog to itself"):
        company_uc.set_catalog_company(reg_a.company.id, reg_a.company.id)

    # Circular A -> B -> A is rejected
    with pytest.raises(DomainValidationError, match="Circular catalog delegation"):
        company_uc.set_catalog_company(reg_a.company.id, reg_b.company.id)
