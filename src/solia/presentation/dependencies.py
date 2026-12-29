"""Dependency container wiring Hexagonal adapters and use cases for FastAPI."""

from dataclasses import dataclass

from fastapi import Request
from sqlalchemy import Engine

from solia.application.ports.ai import AiDraftingPort
from solia.application.ports.pdf import PdfGeneratorPort
from solia.application.ports.persistence import (
    CompanyRepositoryPort,
    ProductRepositoryPort,
    ReceiptRepositoryPort,
)
from solia.application.ports.security import SecretCipherPort, ShareTokenPort
from solia.application.ports.storage import FileStoragePort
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
from solia.infrastructure.ai import GeminiAiDrafter, GroqAiDrafter
from solia.infrastructure.config import AppSettings, load_settings
from solia.infrastructure.identity import DecolectaIdentityLookup
from solia.infrastructure.pdf import FpdfReceiptRenderer
from solia.infrastructure.persistence import (
    SqlAlchemyCompanyRepository,
    SqlAlchemyProductRepository,
    SqlAlchemyReceiptRepository,
    create_db_engine,
    create_session_factory,
)
from solia.infrastructure.security import FernetSecretCipher, HmacShareTokenService
from solia.infrastructure.storage import SupabaseFileStorage
from solia.infrastructure.sunat import (
    JinjaUblXmlRenderer,
    SignXmlSigner,
    ZeepSunatGateway,
)
from solia.presentation.auth import SupabaseJwtVerifier


@dataclass
class AppContainer:
    """Explicit dependency container for Solia's FastAPI application."""

    settings: AppSettings
    jwt_verifier: SupabaseJwtVerifier
    company_repo: CompanyRepositoryPort
    product_repo: ProductRepositoryPort
    receipt_repo: ReceiptRepositoryPort
    secret_cipher: SecretCipherPort
    share_token_service: ShareTokenPort
    file_storage: FileStoragePort
    pdf_generator: PdfGeneratorPort
    company_uc: CompanyManagementUseCase
    catalog_uc: ProductCatalogUseCase
    emit_uc: EmitPersistedReceiptUseCase
    void_uc: VoidPersistedReceiptUseCase
    reconcile_persisted_uc: ReconcilePersistedReceiptUseCase
    identity_lookup_uc: LookupCustomerIdentityUseCase
    draft_from_text_uc: DraftReceiptFromTextUseCase | None = None
    engine: Engine | None = None

    def close(self) -> None:
        """Dispose underlying SQLAlchemy engine resources on shutdown."""
        if self.engine is not None:
            self.engine.dispose()


def _build_optional_ai_drafter(cfg: AppSettings) -> AiDraftingPort | None:
    """Instantiate Gemini (primary) or Groq (optional) drafter when API key is configured."""
    if cfg.llm_provider == "groq" and cfg.groq_api_key:
        return GroqAiDrafter(api_key=cfg.groq_api_key, model=cfg.groq_model)
    if cfg.llm_provider == "gemini" and cfg.gemini_api_key:
        return GeminiAiDrafter(api_key=cfg.gemini_api_key, model=cfg.gemini_model)
    if cfg.gemini_api_key:
        return GeminiAiDrafter(api_key=cfg.gemini_api_key, model=cfg.gemini_model)
    if cfg.groq_api_key:
        return GroqAiDrafter(api_key=cfg.groq_api_key, model=cfg.groq_model)
    return None


def build_production_container(settings: AppSettings | None = None) -> AppContainer:
    """Build the default runtime container backed by Supabase PostgreSQL, Storage, and SUNAT."""
    cfg = settings or load_settings()
    if not cfg.database_url:
        raise RuntimeError("DATABASE_URL is required to initialize Solia API.")
    if not cfg.solia_master_key:
        raise RuntimeError("SOLIA_MASTER_KEY is required to initialize Solia API.")
    if not cfg.supabase_url or not cfg.supabase_service_role_key:
        raise RuntimeError(
            "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required to initialize Solia API."
        )

    engine = create_db_engine(cfg.database_url)
    session_factory = create_session_factory(engine)

    company_repo = SqlAlchemyCompanyRepository(session_factory)
    product_repo = SqlAlchemyProductRepository(session_factory)
    receipt_repo = SqlAlchemyReceiptRepository(session_factory)

    secret_cipher = FernetSecretCipher(cfg.solia_master_key)
    share_token_service = HmacShareTokenService(cfg.solia_master_key)
    file_storage = SupabaseFileStorage(
        supabase_url=cfg.supabase_url,
        service_role_key=cfg.supabase_service_role_key,
        bucket=cfg.supabase_storage_bucket,
    )
    pdf_generator = FpdfReceiptRenderer()

    xml_renderer = JinjaUblXmlRenderer()
    xml_signer = SignXmlSigner()
    sunat_gateway = ZeepSunatGateway(wsdl_url=cfg.sunat_wsdl_url)

    issue_uc = IssueReceiptUseCase(xml_renderer, xml_signer, sunat_gateway)
    reconcile_uc = ReconcileReceiptUseCase(sunat_gateway)

    company_uc = CompanyManagementUseCase(company_repo, secret_cipher)
    catalog_uc = ProductCatalogUseCase(product_repo, company_repo=company_repo)
    emit_uc = EmitPersistedReceiptUseCase(
        company_repo=company_repo,
        receipt_repo=receipt_repo,
        product_repo=product_repo,
        secret_cipher=secret_cipher,
        file_storage=file_storage,
        issue_receipt_use_case=issue_uc,
    )
    void_uc = VoidPersistedReceiptUseCase(
        company_repo=company_repo,
        receipt_repo=receipt_repo,
        secret_cipher=secret_cipher,
        file_storage=file_storage,
        issue_receipt_use_case=issue_uc,
    )
    reconcile_persisted_uc = ReconcilePersistedReceiptUseCase(
        company_repo=company_repo,
        receipt_repo=receipt_repo,
        secret_cipher=secret_cipher,
        file_storage=file_storage,
        reconcile_receipt_use_case=reconcile_uc,
    )

    identity_port = DecolectaIdentityLookup(
        token=cfg.identity_api_token,
        base_url=cfg.identity_api_base_url,
    )
    identity_lookup_uc = LookupCustomerIdentityUseCase(
        receipt_repo=receipt_repo,
        identity_port=identity_port,
    )
    ai_drafter = _build_optional_ai_drafter(cfg)
    draft_from_text_uc = (
        DraftReceiptFromTextUseCase(
            company_repo=company_repo,
            product_repo=product_repo,
            ai_drafter=ai_drafter,
            identity_lookup_uc=identity_lookup_uc,
        )
        if ai_drafter is not None
        else None
    )

    jwt_verifier = SupabaseJwtVerifier(
        supabase_url=cfg.supabase_url,
        jwt_secret=cfg.supabase_jwt_secret,
    )

    return AppContainer(
        settings=cfg,
        jwt_verifier=jwt_verifier,
        company_repo=company_repo,
        product_repo=product_repo,
        receipt_repo=receipt_repo,
        secret_cipher=secret_cipher,
        share_token_service=share_token_service,
        file_storage=file_storage,
        pdf_generator=pdf_generator,
        company_uc=company_uc,
        catalog_uc=catalog_uc,
        emit_uc=emit_uc,
        void_uc=void_uc,
        reconcile_persisted_uc=reconcile_persisted_uc,
        identity_lookup_uc=identity_lookup_uc,
        draft_from_text_uc=draft_from_text_uc,
        engine=engine,
    )


def get_container(request: Request) -> AppContainer:
    """Resolve or lazily initialize the AppContainer attached to FastAPI app.state."""
    container: AppContainer | None = getattr(request.app.state, "container", None)
    if container is None:
        settings: AppSettings | None = getattr(request.app.state, "settings", None)
        container = build_production_container(settings)
        request.app.state.container = container
        request.app.state.owns_container = True
    return container
