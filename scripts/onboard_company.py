"""Idempotent CLI to onboard a real multi-RUC company into Solia with PKCS#12 pre-validation.

Usage:
    python scripts/onboard_company.py \
        --ruc 20123456789 \
        --legal-name "MI EMPRESA S.A.C." \
        --trade-name "MI TIENDA" \
        --address "AV. EL SOL 1450" \
        --ubigeo 150142 \
        --department LIMA \
        --province LIMA \
        --district "VILLA EL SALVADOR" \
        --sunat-env prod \
        --sol-user USUARIO1 \
        --pfx-path certs/mi_empresa.pfx
"""

from __future__ import annotations

import argparse
import getpass
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from solia.application.ports.persistence import CompanyRecord, SeriesRecord
from solia.application.use_cases.company_management import CompanyManagementUseCase
from solia.domain import CompanyProfile, DomainValidationError
from solia.infrastructure.config import load_settings
from solia.infrastructure.persistence import (
    SqlAlchemyCompanyRepository,
    create_db_engine,
    create_session_factory,
)
from solia.infrastructure.security import FernetSecretCipher

EXPIRY_WARNING_DAYS = 30


@dataclass(frozen=True)
class CertificateInfo:
    """Metadata extracted during pre-flight PKCS#12 verification."""

    subject_cn: str
    not_valid_after_utc: datetime
    days_remaining: int

    @property
    def is_expired(self) -> bool:
        """Return True when the certificate has already expired."""
        return self.days_remaining <= 0

    @property
    def is_expiring_soon(self) -> bool:
        """Return True when the certificate expires within 30 days."""
        return 0 < self.days_remaining <= EXPIRY_WARNING_DAYS


@dataclass(frozen=True)
class OnboardResult:
    """Outcome summary returned by ``onboard_company``."""

    action: str  # "created" | "rotated" | "skipped"
    company: CompanyRecord
    series: tuple[SeriesRecord, ...]
    certificate: CertificateInfo


def validate_pkcs12_certificate(
    pfx_bytes: bytes,
    pfx_password: str,
    *,
    reference_utc: datetime | None = None,
) -> CertificateInfo:
    """Verify PKCS#12 bytes & passphrase before touching PostgreSQL and inspect expiration."""
    if not pfx_bytes:
        raise DomainValidationError("Certificate file is empty.")

    password_bytes = pfx_password.encode("utf-8") if pfx_password else None
    try:
        private_key, certificate, _additional = pkcs12.load_key_and_certificates(
            pfx_bytes,
            password_bytes,
        )
    except ValueError as exc:
        raise DomainValidationError(
            "Invalid PKCS#12 certificate or incorrect pfx_password."
        ) from exc

    if private_key is None or certificate is None:
        raise DomainValidationError(
            "PKCS#12 bundle must contain both a private key and a signing certificate."
        )

    cn_attrs = certificate.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    subject_cn = str(cn_attrs[0].value) if cn_attrs else certificate.subject.rfc4514_string()
    expires_utc = certificate.not_valid_after_utc
    now_utc = reference_utc or datetime.now(UTC)
    days_remaining = (expires_utc - now_utc).days

    return CertificateInfo(
        subject_cn=subject_cn,
        not_valid_after_utc=expires_utc,
        days_remaining=days_remaining,
    )


def onboard_company(
    *,
    company_uc: CompanyManagementUseCase,
    profile: CompanyProfile,
    sunat_env: str,
    sol_user: str,
    sol_password: str,
    pfx_bytes: bytes,
    pfx_password: str,
    rotate_credentials: bool = False,
    reference_utc: datetime | None = None,
) -> OnboardResult:
    """Verify certificate and idempotently register or rotate credentials for a company RUC."""
    cert_info = validate_pkcs12_certificate(
        pfx_bytes,
        pfx_password,
        reference_utc=reference_utc,
    )

    existing = company_uc.get_company_by_ruc(profile.ruc)
    if existing is not None:
        if not rotate_credentials:
            return OnboardResult(
                action="skipped",
                company=existing,
                series=(),
                certificate=cert_info,
            )
        updated = company_uc.rotate_company_credentials(
            existing.id,
            sol_user=sol_user,
            sol_password=sol_password,
            pfx_bytes=pfx_bytes,
            pfx_password=pfx_password,
            sunat_env=sunat_env,
        )
        return OnboardResult(
            action="rotated",
            company=updated,
            series=(),
            certificate=cert_info,
        )

    registered = company_uc.register_company(
        profile=profile,
        sol_user=sol_user,
        sol_password=sol_password,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        sunat_env=sunat_env,
    )
    return OnboardResult(
        action="created",
        company=registered.company,
        series=registered.series,
        certificate=cert_info,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for real multi-RUC onboarding."""
    parser = argparse.ArgumentParser(
        description="Idempotently onboard a Peruvian RUC into Solia with PKCS#12 pre-validation.",
    )
    parser.add_argument("--ruc", required=True, help="11-digit Peruvian RUC.")
    parser.add_argument("--legal-name", required=True, help="Registered legal name (Razón Social).")
    parser.add_argument("--trade-name", required=True, help="Commercial name (Nombre Comercial).")
    parser.add_argument("--address", required=True, help="Fiscal street address.")
    parser.add_argument("--ubigeo", required=True, help="6-digit INEI Ubigeo code.")
    parser.add_argument("--department", required=True, help="Fiscal department (e.g., LIMA).")
    parser.add_argument("--province", required=True, help="Fiscal province (e.g., LIMA).")
    parser.add_argument("--district", required=True, help="Fiscal district.")
    parser.add_argument(
        "--address-type-code",
        default="0000",
        help="SUNAT establishment code (default: 0000).",
    )
    parser.add_argument(
        "--sunat-env",
        required=True,
        choices=["beta", "prod"],
        help="Target SUNAT environment: beta or prod.",
    )
    parser.add_argument(
        "--sol-user",
        required=True,
        help="Secondary SOL username (excluding RUC prefix).",
    )
    parser.add_argument(
        "--pfx-path",
        required=True,
        type=Path,
        help="Path to the tenant's .pfx or .p12 digital certificate.",
    )
    parser.add_argument(
        "--sol-password",
        default=None,
        help="Optional secondary SOL password (omit to enter safely via interactive prompt).",
    )
    parser.add_argument(
        "--pfx-password",
        default=None,
        help="Optional PKCS#12 password (omit to enter safely via interactive prompt).",
    )
    parser.add_argument(
        "--rotate-credentials",
        action="store_true",
        help="Rotate SOL credentials, certificate, and sunat_env if the RUC already exists.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint for onboarding a tenant company."""
    args = parse_args(argv)

    pfx_path: Path = args.pfx_path
    if not pfx_path.is_file():
        raise SystemExit(f"ERROR: Certificate file not found: {pfx_path}")
    if pfx_path.suffix.lower() not in {".pfx", ".p12"}:
        raise SystemExit("ERROR: --pfx-path must point to a .pfx or .p12 file.")

    pfx_bytes = pfx_path.read_bytes()
    pfx_password = (
        args.pfx_password
        if args.pfx_password is not None
        else getpass.getpass("PKCS#12 (.pfx/.p12) password: ")
    )
    sol_password = (
        args.sol_password
        if args.sol_password is not None
        else getpass.getpass("Secondary SOL password: ")
    )

    try:
        cert_preview = validate_pkcs12_certificate(pfx_bytes, pfx_password)
    except DomainValidationError as exc:
        raise SystemExit(f"ERROR: Pre-flight certificate validation failed: {exc}") from exc

    print(
        f"Certificate OK: Subject CN='{cert_preview.subject_cn}', "
        f"expires={cert_preview.not_valid_after_utc:%Y-%m-%d %H:%M UTC} "
        f"({cert_preview.days_remaining} days remaining)"
    )
    if cert_preview.is_expired:
        print("WARNING: This digital certificate is ALREADY EXPIRED. SUNAT will reject signatures.")
    elif cert_preview.is_expiring_soon:
        print(
            f"WARNING: This digital certificate expires in {cert_preview.days_remaining} days "
            f"(<= {EXPIRY_WARNING_DAYS} days). Plan renewal promptly."
        )

    settings = load_settings()
    if not settings.database_url:
        raise SystemExit("ERROR: DATABASE_URL is not configured in environment/.env.")
    if not settings.solia_master_key:
        raise SystemExit("ERROR: SOLIA_MASTER_KEY is not configured in environment/.env.")

    profile = CompanyProfile(
        ruc=args.ruc.strip(),
        legal_name=args.legal_name.strip(),
        trade_name=args.trade_name.strip(),
        ubigeo=args.ubigeo.strip(),
        address=args.address.strip(),
        department=args.department.strip(),
        province=args.province.strip(),
        district=args.district.strip(),
        address_type_code=args.address_type_code.strip(),
    )

    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    company_repo = SqlAlchemyCompanyRepository(session_factory)
    cipher = FernetSecretCipher(settings.solia_master_key)
    company_uc = CompanyManagementUseCase(company_repo, cipher)

    try:
        result = onboard_company(
            company_uc=company_uc,
            profile=profile,
            sunat_env=args.sunat_env,
            sol_user=args.sol_user.strip(),
            sol_password=sol_password,
            pfx_bytes=pfx_bytes,
            pfx_password=pfx_password,
            rotate_credentials=bool(args.rotate_credentials),
        )
    finally:
        engine.dispose()

    if result.action == "skipped":
        print(
            f"Company RUC {result.company.profile.ruc} already exists "
            f"(id={result.company.id}, sunat_env={result.company.sunat_env}). "
            "No changes made. Pass --rotate-credentials to update secrets."
        )
    elif result.action == "rotated":
        print(
            f"Rotated encrypted credentials for RUC {result.company.profile.ruc} "
            f"(id={result.company.id}, sunat_env={result.company.sunat_env})."
        )
    else:
        series_codes = ", ".join(s.series for s in result.series)
        print(
            f"Onboarded company '{result.company.profile.trade_name}' "
            f"(RUC {result.company.profile.ruc}, id={result.company.id}, "
            f"sunat_env={result.company.sunat_env}) with default series: {series_codes}"
        )


if __name__ == "__main__":
    main()
