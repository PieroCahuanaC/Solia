"""Unit tests for GeminiAiDrafter, GroqAiDrafter, and DraftReceiptFromTextUseCase."""

from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
import requests

from solia.application.ports.persistence import PersistedReceiptRecord
from solia.application.use_cases.ai_drafting import DraftReceiptFromTextUseCase
from solia.application.use_cases.company_management import CompanyManagementUseCase
from solia.application.use_cases.identity_lookup import LookupCustomerIdentityUseCase
from solia.application.use_cases.product_catalog import ProductCatalogUseCase
from solia.domain import (
    AiExtractedIntent,
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    DraftedLineItem,
    LineItemInput,
    Product,
    Receipt,
    ReceiptStatus,
    calculate_receipt_totals,
)
from solia.infrastructure.ai import GeminiAiDrafter, GroqAiDrafter
from solia.infrastructure.ai.prompts import AiDraftExtractionSchema, ExtractedLineItemSchema
from solia.infrastructure.persistence import (
    Base,
    SqlAlchemyCompanyRepository,
    SqlAlchemyProductRepository,
    SqlAlchemyReceiptRepository,
    create_db_engine,
    create_session_factory,
)
from solia.infrastructure.security import FernetSecretCipher, generate_master_key


class TestGeminiAndGroqAdapters:
    """Verify Structured Outputs parsing and Decimal conversion for Gemini and Groq."""

    def test_gemini_drafter_maps_parsed_structured_output_to_domain(self) -> None:
        prod_id = uuid4()
        fake_parsed = AiDraftExtractionSchema(
            document_type="03",
            customer_id_type="1",
            customer_id_number="45678912",
            customer_name=None,
            items=[
                ExtractedLineItemSchema(
                    description="CÓMODA DE MELAMINA 1.20M CON ESPEJO",
                    quantity="1",
                    unit_price="360.00",
                    igv_included=True,
                    matched_product_id=str(prod_id),
                    suggested_new_product=False,
                ),
                ExtractedLineItemSchema(
                    description="SILLA DE METAL",
                    quantity="2",
                    unit_price="55.00",
                    igv_included=True,
                    matched_product_id=None,
                    suggested_new_product=True,
                    suggested_category="Sillas",
                ),
            ],
            whatsapp_phone="987-654-321",
        )
        fake_client = MagicMock()
        fake_client.models.generate_content.return_value = SimpleNamespace(
            parsed=fake_parsed,
            text="",
        )

        drafter = GeminiAiDrafter(api_key="test-key", model="gemini-2.5-flash", client=fake_client)
        intent = drafter.extract_draft("boleta 1 comoda a 360 y 2 sillas a 55", catalog=[])

        assert intent.document_type == DocumentType.BOLETA
        assert intent.customer_id_type == CustomerIdType.DNI
        assert intent.customer_id_number == "45678912"
        assert intent.whatsapp_phone == "987654321"
        assert len(intent.items) == 2
        assert intent.items[0].unit_price == Decimal("360.00")
        assert intent.items[0].matched_product_id == prod_id
        assert intent.items[1].suggested_new_product is True
        assert intent.items[1].suggested_category == "Sillas"

    def test_gemini_drafter_falls_back_to_raw_json_text(self) -> None:
        raw_json = (
            '{"document_type":"01","customer_id_type":"6","customer_id_number":"20601234567",'
            '"items":[{"description":"ESCRITORIO","quantity":"10","unit_price":"150.00",'
            '"igv_included":true}]}'
        )
        fake_client = MagicMock()
        fake_client.models.generate_content.return_value = SimpleNamespace(
            parsed=None,
            text=raw_json,
        )

        drafter = GeminiAiDrafter(api_key="test-key", client=fake_client)
        intent = drafter.extract_draft("factura ruc 20601234567 10 escritorios a 150", catalog=[])

        assert intent.document_type == DocumentType.FACTURA
        assert intent.items[0].quantity == Decimal("10")
        assert intent.items[0].unit_price == Decimal("150.00")

    def test_groq_drafter_parses_openai_compatible_json(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": (
                            '{"document_type":"03","items":['
                            '{"description":"CAMA 2 PLAZAS","quantity":"1","unit_price":"400.00"},'
                            '{"description":"COLCHÓN","quantity":"1","unit_price":"250.00"}'
                            "]}"
                        )
                    }
                }
            ]
        }
        monkeypatch.setattr(requests, "post", MagicMock(return_value=mock_resp))

        drafter = GroqAiDrafter(api_key="groq-test-key", model="openai/gpt-oss-120b")
        intent = drafter.extract_draft("boleta cama a 400 + colchon a 250", catalog=[])

        assert intent.document_type == DocumentType.BOLETA
        assert len(intent.items) == 2
        assert intent.items[0].unit_price == Decimal("400.00")
        assert intent.items[1].unit_price == Decimal("250.00")


class FakeDrafter:
    def __init__(self, intent: AiExtractedIntent) -> None:
        self._intent = intent

    def extract_draft(
        self,
        prompt_text: str,
        catalog: Sequence[Product],
    ) -> AiExtractedIntent:
        del prompt_text, catalog
        return self._intent


@pytest.fixture
def draft_db() -> Iterator[
    tuple[
        SqlAlchemyCompanyRepository,
        SqlAlchemyProductRepository,
        SqlAlchemyReceiptRepository,
        CompanyManagementUseCase,
        ProductCatalogUseCase,
    ]
]:
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    company_repo = SqlAlchemyCompanyRepository(session_factory)
    product_repo = SqlAlchemyProductRepository(session_factory)
    receipt_repo = SqlAlchemyReceiptRepository(session_factory)
    cipher = FernetSecretCipher(generate_master_key())
    company_uc = CompanyManagementUseCase(company_repo, cipher)
    catalog_uc = ProductCatalogUseCase(product_repo)

    try:
        yield company_repo, product_repo, receipt_repo, company_uc, catalog_uc
    finally:
        engine.dispose()


def test_draft_use_case_matches_catalog_warns_min_price_strips_hallucinated_id_and_caches_dni(
    draft_db: tuple[
        SqlAlchemyCompanyRepository,
        SqlAlchemyProductRepository,
        SqlAlchemyReceiptRepository,
        CompanyManagementUseCase,
        ProductCatalogUseCase,
    ],
) -> None:
    company_repo, product_repo, receipt_repo, company_uc, catalog_uc = draft_db

    reg = company_uc.register_company(
        profile=CompanyProfile(
            ruc="20000000001",
            legal_name="HYCA S.A.C.",
            trade_name="MUEBLERÍA PIERO",
            ubigeo="150142",
            address="AV. EL SOL 1450",
            department="LIMA",
            province="LIMA",
            district="VILLA EL SALVADOR",
        ),
        sol_user="MODDATOS",
        sol_password="moddatos",
        pfx_bytes=b"PFX",
        pfx_password="pass",
    )
    company_id = reg.company.id

    # Seed catalog item with min_price = 130.00
    chair = catalog_uc.create_product(
        company_id=company_id,
        canonical_name="Silla de metal",
        suggested_price=Decimal("150.00"),
        min_price=Decimal("130.00"),
    )

    # Seed prior receipt so DNI 45678912 is already in local PostgreSQL cache
    prior_totals = calculate_receipt_totals(
        [LineItemInput("Silla", Decimal("1"), Decimal("150.00"))]
    )
    prior_receipt = Receipt(
        document_type=DocumentType.BOLETA,
        series="B001",
        correlative=1,
        issue_date=date(2026, 12, 26),
        issue_time=time(10, 0, 0),
        company=reg.company.profile,
        customer=Customer(CustomerIdType.DNI, "45678912", "JUAN PÉREZ GARCÍA"),
        totals=prior_totals,
        status=ReceiptStatus.ACCEPTED,
        digest_value="PRIOR==",
    )
    receipt_repo.save_receipt(
        PersistedReceiptRecord(
            id=uuid4(),
            company_id=company_id,
            reference_receipt_id=None,
            receipt=prior_receipt,
            xml_storage_path="x.xml",
            cdr_storage_path="r.xml",
            created_at=datetime.now(UTC),
        )
    )

    # AI returns combo: 1 matched item below min_price + 1 item with hallucinated product UUID
    hallucinated_id = uuid4()
    fake_intent = AiExtractedIntent(
        document_type=DocumentType.BOLETA,
        customer_id_type=CustomerIdType.DNI,
        customer_id_number="45678912",
        customer_name=None,
        items=(
            DraftedLineItem(
                description="Silla de metal",
                quantity=Decimal("2"),
                unit_price=Decimal("120.00"),
                matched_product_id=chair.id,
            ),
            DraftedLineItem(
                description="Cómoda de melamina 1.20m",
                quantity=Decimal("1"),
                unit_price=Decimal("360.00"),
                matched_product_id=hallucinated_id,
                suggested_new_product=True,
                suggested_category="Dormitorio",
            ),
        ),
    )

    external_identity = MagicMock()
    lookup_uc = LookupCustomerIdentityUseCase(receipt_repo, external_identity)
    draft_uc = DraftReceiptFromTextUseCase(
        company_repo=company_repo,
        product_repo=product_repo,
        ai_drafter=FakeDrafter(fake_intent),
        identity_lookup_uc=lookup_uc,
    )

    preview = draft_uc.execute(company_id, "boleta DNI 45678912 2 sillas a 120 y 1 comoda a 360")

    # Local cache resolved DNI without hitting external API
    external_identity.lookup_dni.assert_not_called()
    assert preview.customer.legal_name == "JUAN PÉREZ GARCÍA"
    assert preview.customer.lookup_source == "local_cache"

    # Catalog match verified, hallucinated UUID stripped, soft warning raised
    assert preview.items[0].matched_product_id == chair.id
    assert preview.items[1].matched_product_id is None
    assert len(preview.price_warnings) == 1
    assert preview.price_warnings[0].offered_price == Decimal("120.00")

    # Deterministic Decimal totals: 2*120 + 360 = 600.00
    assert preview.ready_to_emit is True
    assert preview.totals is not None
    assert preview.totals.payable_total == Decimal("600.00")

    # HITL safety: still only the 1 prior receipt in DB; correlative untouched (0)
    assert len(receipt_repo.list_receipts(company_id)) == 1
    series_b001 = next(s for s in company_repo.list_series(company_id) if s.series == "B001")
    assert series_b001.current_correlative == 0
