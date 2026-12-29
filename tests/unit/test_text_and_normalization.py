"""Unit tests for diacritic-insensitive search and mandatory Spanish uppercase normalization."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, time
from decimal import Decimal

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
    EmitLineItemRequest,
    EmitPersistedReceiptUseCase,
)
from solia.application.use_cases.product_catalog import ProductCatalogUseCase
from solia.domain import (
    AiExtractedIntent,
    CompanyProfile,
    Customer,
    CustomerIdType,
    DocumentType,
    DraftedLineItem,
    Product,
    Receipt,
    fold_diacritics,
    matches_diacritic_insensitive,
    normalize_upper,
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


class _StubRenderer:
    def render(self, receipt: Receipt) -> str:
        return f"<Doc id='{receipt.sunat_filename}'/>"


class _StubSigner:
    def sign(self, xml_str: str, pfx_bytes: bytes, pfx_password: str) -> SignedXmlResult:
        del pfx_bytes, pfx_password
        return SignedXmlResult(xml_bytes=xml_str.encode("ISO-8859-1"), digest_value="NORM-DIG==")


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


class _StubIdentity:
    def lookup_dni(self, dni: str) -> IdentityLookupResult | None:
        del dni
        return None

    def lookup_ruc(self, ruc: str) -> IdentityLookupResult | None:
        del ruc
        return None


class _AccentlessAiDrafter:
    """Returns accent-free lowercase item description without product_id to test fallback."""

    def extract_draft(
        self,
        prompt_text: str,
        catalog: Sequence[Product],
    ) -> AiExtractedIntent:
        del prompt_text, catalog
        return AiExtractedIntent(
            document_type=DocumentType.BOLETA,
            customer_id_type=CustomerIdType.DNI,
            customer_id_number="45678912",
            customer_name="maría peña",
            items=(
                DraftedLineItem(
                    description="comoda de melamina 1.20m",
                    quantity=Decimal("1"),
                    unit_price=Decimal("300.00"),
                    igv_included=True,
                    matched_product_id=None,
                ),
                DraftedLineItem(
                    description="Planchador",
                    quantity=Decimal("1"),
                    unit_price=Decimal("45.00"),
                    igv_included=True,
                    matched_product_id=None,
                ),
            ),
        )


def test_domain_text_helpers_fold_diacritics_and_preserve_spanish_uppercase() -> None:
    assert fold_diacritics("  CÓMODA   DE MELAMINA  ") == "comoda de melamina"
    assert fold_diacritics("COLCHÓN CISNE 2 PLZ") == "colchon cisne 2 plz"
    assert fold_diacritics("SOFÁ ÑANDÚ Ü") == "sofa nandu u"

    assert matches_diacritic_insensitive("", "CÓMODA") is True
    assert matches_diacritic_insensitive("comoda 1.20", "CÓMODA DE MELAMINA 1.20M") is True
    assert matches_diacritic_insensitive("colchon", "COLCHÓN CISNE 2 PLZ") is True
    assert matches_diacritic_insensitive("sofa", "SOFÁ CAMA", None) is True
    assert matches_diacritic_insensitive("dormitorio", "ROPERO", "Dormitorio") is True
    assert matches_diacritic_insensitive("escritorio", "CÓMODA DE MELAMINA") is False

    assert normalize_upper("  Planchador  ") == "PLANCHADOR"
    assert normalize_upper("  maría peña ñandú ü  ") == "MARÍA PEÑA ÑANDÚ Ü"


def test_diacritic_search_and_uppercase_normalization_end_to_end() -> None:
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    company_repo = SqlAlchemyCompanyRepository(session_factory)
    product_repo = SqlAlchemyProductRepository(session_factory)
    receipt_repo = SqlAlchemyReceiptRepository(session_factory)
    cipher = FernetSecretCipher(generate_master_key())
    storage = InMemoryFileStorage()
    gateway = _StubGateway()

    company_uc = CompanyManagementUseCase(company_repo, cipher)
    catalog_uc = ProductCatalogUseCase(product_repo, company_repo=company_repo)
    issue_uc = IssueReceiptUseCase(_StubRenderer(), _StubSigner(), gateway)
    emit_uc = EmitPersistedReceiptUseCase(
        company_repo, receipt_repo, product_repo, cipher, storage, issue_uc
    )
    identity_uc = LookupCustomerIdentityUseCase(receipt_repo, _StubIdentity())
    draft_uc = DraftReceiptFromTextUseCase(
        company_repo, product_repo, _AccentlessAiDrafter(), identity_uc
    )

    try:
        reg = company_uc.register_company(
            profile=CompanyProfile(
                ruc="20123456789",
                legal_name="INVERSIONES HYCA C & H S.A.C.",
                trade_name="INVERSIONES HYCA",
                ubigeo="150142",
                address="AV. EL SOL 1450",
                department="LIMA",
                province="LIMA",
                district="VILLA EL SALVADOR",
            ),
            sol_user="SOLIAAPI",
            sol_password="secret",
            pfx_bytes=b"FAKE-PFX",
            pfx_password="pfx",
            sunat_env="prod",
        )
        company_id = reg.company.id

        # 1. Creating products normalizes canonical_name to UPPERCASE while keeping Spanish accents
        comoda = catalog_uc.create_product(
            company_id=company_id,
            canonical_name="  cómoda de melamina 1.20m ",
            category="Dormitorio",
            suggested_price=Decimal("360.00"),
            min_price=Decimal("320.00"),
        )
        colchon = catalog_uc.create_product(
            company_id=company_id,
            canonical_name="colchón cisne 2 plz",
            category="Dormitorio",
            suggested_price=Decimal("420.00"),
        )
        sofa = catalog_uc.create_product(
            company_id=company_id,
            canonical_name="sofá cama 3 cuerpos",
            category="Sala",
            suggested_price=Decimal("890.00"),
        )

        assert comoda.canonical_name == "CÓMODA DE MELAMINA 1.20M"
        assert colchon.canonical_name == "COLCHÓN CISNE 2 PLZ"
        assert sofa.canonical_name == "SOFÁ CAMA 3 CUERPOS"

        # Updating also normalizes canonical_name to UPPERCASE
        updated_sofa = catalog_uc.update_product(
            company_id=company_id,
            product_id=sofa.id,
            canonical_name="sofá cama edición ñandú",
            category="Sala",
            suggested_price=Decimal("920.00"),
        )
        assert updated_sofa.canonical_name == "SOFÁ CAMA EDICIÓN ÑANDÚ"

        # 2. Accent-free search finds accented products without altering stored accents
        assert [p.canonical_name for p in catalog_uc.search_products(company_id, "comoda")] == [
            "CÓMODA DE MELAMINA 1.20M"
        ]
        assert [p.canonical_name for p in catalog_uc.search_products(company_id, "colchon")] == [
            "COLCHÓN CISNE 2 PLZ"
        ]
        assert [p.canonical_name for p in catalog_uc.search_products(company_id, "sofa")] == [
            "SOFÁ CAMA EDICIÓN ÑANDÚ"
        ]

        # 3. AI drafting matches "comoda" -> "CÓMODA DE MELAMINA 1.20M", triggers min_price warning,
        #    and normalizes both item descriptions and customer_name to UPPERCASE
        preview = draft_uc.execute(company_id, "boleta 1 comoda a 300 y 1 planchador a 45")
        assert preview.customer.legal_name == "MARÍA PEÑA"
        assert preview.items[0].matched_product_id == comoda.id
        assert preview.items[0].description == "CÓMODA DE MELAMINA 1.20M"
        assert preview.items[1].matched_product_id is None
        assert preview.items[1].description == "PLANCHADOR"
        assert len(preview.price_warnings) == 1
        assert preview.price_warnings[0].product_id == comoda.id

        # 4. Manual emission normalizes item description & customer name to UPPERCASE
        emitted = emit_uc.execute(
            company_id=company_id,
            document_type=DocumentType.BOLETA,
            series="B001",
            customer=Customer(CustomerIdType.DNI, "45678912", "juan pérez ñandú"),
            items=[
                EmitLineItemRequest(
                    description="Planchador",
                    quantity=Decimal("1"),
                    unit_price=Decimal("45.00"),
                )
            ],
            issue_date=date(2026, 12, 29),
            issue_time=time(14, 0, 0),
        )
        assert emitted.record.receipt.customer.legal_name == "JUAN PÉREZ ÑANDÚ"
        assert emitted.record.receipt.totals.items[0].description == "PLANCHADOR"

        reloaded = receipt_repo.get_receipt_by_id(emitted.record.id)
        assert reloaded is not None
        assert reloaded.receipt.customer.legal_name == "JUAN PÉREZ ÑANDÚ"
        assert reloaded.receipt.totals.items[0].description == "PLANCHADOR"
    finally:
        engine.dispose()
