"""Unit tests for operational CLI scripts (onboard_company.py and import_catalog.py)."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from solia.application.use_cases.company_management import CompanyManagementUseCase
from solia.application.use_cases.product_catalog import ProductCatalogUseCase
from solia.domain import CompanyProfile, DomainValidationError
from solia.infrastructure.persistence import (
    Base,
    SqlAlchemyCompanyRepository,
    SqlAlchemyProductRepository,
    create_db_engine,
    create_session_factory,
)
from solia.infrastructure.security import FernetSecretCipher, generate_master_key

_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_script(module_name: str) -> ModuleType:
    path = _SCRIPTS_DIR / f"{module_name}.py"
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _make_test_pfx(
    password: str,
    *,
    common_name: str = "20123456789",
    valid_days: int = 365,
) -> bytes:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "PE"),
            x509.NameAttribute(NameOID.COMMON_NAME, common_name),
        ]
    )
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=valid_days))
        .sign(private_key, hashes.SHA256())
    )
    return pkcs12.serialize_key_and_certificates(
        name=b"solia-test",
        key=private_key,
        cert=cert,
        cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(password.encode("utf-8")),
    )


def _sample_profile(ruc: str = "20123456789") -> CompanyProfile:
    return CompanyProfile(
        ruc=ruc,
        legal_name="INVERSIONES DEMO S.A.C.",
        trade_name="TIENDA DEMO",
        ubigeo="150142",
        address="AV. EL SOL 1450",
        department="LIMA",
        province="LIMA",
        district="VILLA EL SALVADOR",
    )


class TestOnboardCompanyScript:
    """Verify PKCS#12 pre-flight checks, idempotency, and credential rotation."""

    def test_validate_pkcs12_accepts_valid_cert_and_rejects_wrong_password(self) -> None:
        mod = _load_script("onboard_company")
        pfx_bytes = _make_test_pfx("correct-pass", common_name="CN-SOLIA-PROD", valid_days=20)

        info = mod.validate_pkcs12_certificate(pfx_bytes, "correct-pass")
        assert info.subject_cn == "CN-SOLIA-PROD"
        assert info.is_expired is False
        assert info.is_expiring_soon is True

        with pytest.raises(DomainValidationError, match="incorrect pfx_password"):
            mod.validate_pkcs12_certificate(pfx_bytes, "wrong-pass")

    def test_onboard_is_idempotent_and_supports_rotate_credentials(self) -> None:
        mod = _load_script("onboard_company")
        engine = create_db_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        session_factory = create_session_factory(engine)
        company_repo = SqlAlchemyCompanyRepository(session_factory)
        cipher = FernetSecretCipher(generate_master_key())
        company_uc = CompanyManagementUseCase(company_repo, cipher)

        pfx_v1 = _make_test_pfx("pass-v1")
        pfx_v2 = _make_test_pfx("pass-v2")

        try:
            # 1. Initial onboarding creates company + 4 default series
            created = mod.onboard_company(
                company_uc=company_uc,
                profile=_sample_profile(),
                sunat_env="prod",
                sol_user="SOLUSER1",
                sol_password="sol-password-1",
                pfx_bytes=pfx_v1,
                pfx_password="pass-v1",
            )
            assert created.action == "created"
            assert created.company.sunat_env == "prod"
            assert len(created.series) == 4
            assert cipher.decrypt_text(created.company.sol_password_encrypted) == "sol-password-1"

            # 2. Re-running without --rotate-credentials skips without overwriting
            skipped = mod.onboard_company(
                company_uc=company_uc,
                profile=_sample_profile(),
                sunat_env="beta",
                sol_user="OTHERUSER",
                sol_password="sol-password-2",
                pfx_bytes=pfx_v2,
                pfx_password="pass-v2",
                rotate_credentials=False,
            )
            assert skipped.action == "skipped"
            assert skipped.company.sol_user == "SOLUSER1"
            assert skipped.company.sunat_env == "prod"

            # 3. Re-running with --rotate-credentials updates encrypted secrets cleanly
            rotated = mod.onboard_company(
                company_uc=company_uc,
                profile=_sample_profile(),
                sunat_env="prod",
                sol_user="SOLUSER2",
                sol_password="sol-password-2",
                pfx_bytes=pfx_v2,
                pfx_password="pass-v2",
                rotate_credentials=True,
            )
            assert rotated.action == "rotated"
            assert rotated.company.sol_user == "SOLUSER2"
            assert cipher.decrypt_text(rotated.company.sol_password_encrypted) == "sol-password-2"
            assert cipher.decrypt_bytes(rotated.company.pfx_encrypted) == pfx_v2
            assert cipher.decrypt_text(rotated.company.pfx_password_encrypted) == "pass-v2"
        finally:
            engine.dispose()


class TestImportCatalogScript:
    """Verify strict Decimal JSON parsing, deduplication, --update-existing, and --dry-run."""

    def test_parse_catalog_json_rejects_float_prices_and_parses_template(self) -> None:
        mod = _load_script("import_catalog")

        template_text = (_SCRIPTS_DIR / "catalog_template.example.json").read_text(encoding="utf-8")
        rows = mod.parse_catalog_json(template_text)
        assert len(rows) == 3
        assert rows[0].suggested_price == Decimal("360.00")
        assert rows[0].min_price == Decimal("320.00")

        bad_json = json.dumps(
            [
                {
                    "canonical_name": "SILLA",
                    "category": "Sillas",
                    "suggested_price": 55.5,  # float MUST be rejected
                }
            ]
        )
        with pytest.raises(DomainValidationError, match="never a float"):
            mod.parse_catalog_json(bad_json)

    def test_import_catalog_dry_run_skip_duplicates_and_update_existing(self) -> None:
        mod = _load_script("import_catalog")
        engine = create_db_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        session_factory = create_session_factory(engine)
        company_repo = SqlAlchemyCompanyRepository(session_factory)
        product_repo = SqlAlchemyProductRepository(session_factory)
        cipher = FernetSecretCipher(generate_master_key())
        company_uc = CompanyManagementUseCase(company_repo, cipher)
        catalog_uc = ProductCatalogUseCase(product_repo)

        try:
            reg = company_uc.register_company(
                profile=_sample_profile("20987654321"),
                sol_user="SOLIAAPI",
                sol_password="secret",
                pfx_bytes=b"FAKE-PFX",
                pfx_password="pfx",
                sunat_env="prod",
            )
            initial_rows = mod.parse_catalog_json(
                json.dumps(
                    [
                        {
                            "canonical_name": "SILLA DE METAL",
                            "category": "Sillas",
                            "suggested_price": "55.00",
                            "min_price": "48.00",
                        },
                        {
                            "canonical_name": "VELADOR DE MELAMINA",
                            "category": "Dormitorio",
                            "suggested_price": "120.00",
                        },
                    ]
                )
            )

            # 1. Dry-run reports 2 created without writing to DB
            dry_summary = mod.import_catalog(
                company_repo=company_repo,
                catalog_uc=catalog_uc,
                ruc="20987654321",
                rows=initial_rows,
                dry_run=True,
            )
            assert dry_summary.created == 2
            assert dry_summary.dry_run is True
            assert catalog_uc.list_active_products(reg.company.id) == []

            # 2. Real import creates 2 products
            first_summary = mod.import_catalog(
                company_repo=company_repo,
                catalog_uc=catalog_uc,
                ruc="20987654321",
                rows=initial_rows,
            )
            assert (first_summary.created, first_summary.updated, first_summary.skipped) == (
                2,
                0,
                0,
            )
            assert len(catalog_uc.list_active_products(reg.company.id)) == 2

            # 3. Second import with 1 duplicate (different case/spacing) + 1 new skips duplicate
            second_rows = mod.parse_catalog_json(
                json.dumps(
                    [
                        {
                            "canonical_name": "  silla   de metal ",
                            "category": "Comedor",
                            "suggested_price": "60.00",
                            "min_price": "50.00",
                        },
                        {
                            "canonical_name": "ESCRITORIO DE MELAMINA",
                            "category": "Oficina",
                            "suggested_price": "180.00",
                            "min_price": "150.00",
                        },
                    ]
                )
            )
            second_summary = mod.import_catalog(
                company_repo=company_repo,
                catalog_uc=catalog_uc,
                ruc="20987654321",
                rows=second_rows,
                update_existing=False,
            )
            assert (second_summary.created, second_summary.updated, second_summary.skipped) == (
                1,
                0,
                1,
            )

            # 4. Re-running with --update-existing updates SILLA DE METAL price & category
            update_summary = mod.import_catalog(
                company_repo=company_repo,
                catalog_uc=catalog_uc,
                ruc="20987654321",
                rows=second_rows,
                update_existing=True,
            )
            assert (update_summary.created, update_summary.updated, update_summary.skipped) == (
                0,
                2,
                0,
            )
            products_by_name = {
                p.canonical_name: p for p in catalog_uc.list_active_products(reg.company.id)
            }
            assert products_by_name["SILLA DE METAL"].suggested_price == Decimal("60.00")
            assert products_by_name["SILLA DE METAL"].min_price == Decimal("50.00")
            assert products_by_name["SILLA DE METAL"].category == "Comedor"
        finally:
            engine.dispose()
