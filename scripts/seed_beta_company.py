"""Idempotent CLI script to seed a ready-to-test SUNAT Beta company and furniture catalog.

Usage:
    python scripts/seed_beta_company.py
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from solia.application.use_cases.company_management import CompanyManagementUseCase
from solia.application.use_cases.product_catalog import ProductCatalogUseCase
from solia.domain import CompanyProfile, DuplicateResourceError
from solia.infrastructure.config import load_settings
from solia.infrastructure.persistence import (
    SqlAlchemyCompanyRepository,
    SqlAlchemyProductRepository,
    create_db_engine,
    create_session_factory,
)
from solia.infrastructure.security import FernetSecretCipher

BETA_RUC = "20000000001"

DEFAULT_FURNITURE_CATALOG: tuple[tuple[str, str, Decimal, Decimal], ...] = (
    (
        "CÓMODA DE MELAMINA 1.20M CON ESPEJO",
        "Dormitorio",
        Decimal("360.00"),
        Decimal("320.00"),
    ),
    ("SILLA DE METAL", "Sillas", Decimal("55.00"), Decimal("48.00")),
    ("COLCHÓN CISNE 2 PLZ", "Dormitorio", Decimal("420.00"), Decimal("380.00")),
    ("CAMA DE 2 PLZ", "Dormitorio", Decimal("450.00"), Decimal("400.00")),
    ("ESCRITORIO DE MELAMINA", "Oficina", Decimal("180.00"), Decimal("150.00")),
    ("ROPERO DE MELAMINA 1.20", "Dormitorio", Decimal("580.00"), Decimal("520.00")),
    ("VELADOR DE MELAMINA", "Dormitorio", Decimal("120.00"), Decimal("100.00")),
    ("JUEGO DE SALA 4 PZAS", "Sala", Decimal("1250.00"), Decimal("1100.00")),
)


def _generate_in_memory_beta_pfx(password: str) -> bytes:
    """Create a temporary self-signed RSA-2048 PKCS#12 bundle strictly in memory."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "PE"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "INVERSIONES HYCA C & H S.A.C."),
            x509.NameAttribute(NameOID.COMMON_NAME, BETA_RUC),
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
        .not_valid_after(now + timedelta(days=365))
        .sign(private_key, hashes.SHA256())
    )
    return pkcs12.serialize_key_and_certificates(
        name=b"solia-beta",
        key=private_key,
        cert=certificate,
        cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(password.encode("utf-8")),
    )


def main() -> None:
    """Seed SUNAT Beta company (RUC 20000000001) and 8 furniture catalog items idempotently."""
    settings = load_settings()
    if not settings.database_url:
        raise SystemExit("ERROR: DATABASE_URL is not configured in .env.")
    if not settings.solia_master_key:
        raise SystemExit("ERROR: SOLIA_MASTER_KEY is not configured in .env.")

    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    company_repo = SqlAlchemyCompanyRepository(session_factory)
    product_repo = SqlAlchemyProductRepository(session_factory)
    cipher = FernetSecretCipher(settings.solia_master_key)

    company_uc = CompanyManagementUseCase(company_repo, cipher)
    catalog_uc = ProductCatalogUseCase(product_repo)

    try:
        existing = company_repo.get_company_by_ruc(BETA_RUC)
        if existing is None:
            pfx_password = "solia-beta-local-cert"
            pfx_bytes = _generate_in_memory_beta_pfx(pfx_password)
            registered = company_uc.register_company(
                profile=CompanyProfile(
                    ruc=BETA_RUC,
                    legal_name="INVERSIONES HYCA C & H S.A.C.",
                    trade_name="COMERCIAL PIERO (BETA)",
                    ubigeo="150142",
                    address="AV. EL SOL 1450 - PARQUE INDUSTRIAL",
                    department="LIMA",
                    province="LIMA",
                    district="VILLA EL SALVADOR",
                ),
                sol_user="MODDATOS",
                sol_password="moddatos",
                pfx_bytes=pfx_bytes,
                pfx_password=pfx_password,
                sunat_env="beta",
            )
            company_id = registered.company.id
            series_codes = ", ".join(s.series for s in registered.series)
            print(
                f"Created Beta company '{registered.company.profile.trade_name}' "
                f"(RUC {BETA_RUC}, id={company_id}) with series: {series_codes}"
            )
        else:
            company_id = existing.id
            print(
                f"Beta company RUC {BETA_RUC} already exists "
                f"('{existing.profile.trade_name}', id={company_id})."
            )

        created_count = 0
        for name, category, suggested_price, min_price in DEFAULT_FURNITURE_CATALOG:
            try:
                catalog_uc.create_product(
                    company_id=company_id,
                    canonical_name=name,
                    category=category,
                    suggested_price=suggested_price,
                    min_price=min_price,
                )
                created_count += 1
            except DuplicateResourceError:
                continue

        total_products = len(catalog_uc.list_active_products(company_id))
        print(
            f"Catalog ready: {created_count} new products added "
            f"({total_products} active products total)."
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
