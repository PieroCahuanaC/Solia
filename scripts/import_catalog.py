"""Idempotent CLI to import or update a tenant's canonical product catalog from JSON.

Usage:
    python scripts/import_catalog.py --ruc 20123456789 --file scripts/catalog_template.example.json
    python scripts/import_catalog.py --ruc 20123456789 --file catalog.json --update-existing
    python scripts/import_catalog.py --ruc 20123456789 --file catalog.json --dry-run
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from solia.application.ports.persistence import CompanyRepositoryPort
from solia.application.use_cases.product_catalog import ProductCatalogUseCase
from solia.domain import DomainValidationError, ResourceNotFoundError
from solia.infrastructure.config import load_settings
from solia.infrastructure.persistence import (
    SqlAlchemyCompanyRepository,
    SqlAlchemyProductRepository,
    create_db_engine,
    create_session_factory,
)

_TWO_DECIMALS = Decimal("0.01")


@dataclass(frozen=True)
class CatalogImportRow:
    """Validated canonical product row parsed from an import JSON file."""

    canonical_name: str
    category: str | None
    suggested_price: Decimal
    min_price: Decimal | None = None


@dataclass(frozen=True)
class CatalogImportSummary:
    """Counters summarizing an idempotent catalog import run."""

    created: int
    updated: int
    skipped: int
    dry_run: bool
    delegated_to_ruc: str | None = None
    delegated_to_trade_name: str | None = None


def _normalize_name(name: str) -> str:
    return " ".join(name.strip().split()).lower()


def _parse_strict_decimal_price(value: Any, *, field_name: str, row_index: int) -> Decimal:
    """Parse a positive Decimal price from JSON while explicitly rejecting floats/booleans."""
    if isinstance(value, bool | float):
        raise DomainValidationError(
            f"Row {row_index}: '{field_name}' must be a quoted decimal string (e.g. \"150.00\") "
            "or integer, never a float."
        )
    if not isinstance(value, str | int):
        raise DomainValidationError(
            f"Row {row_index}: '{field_name}' must be a decimal string or integer."
        )
    raw = str(value).strip()
    if not raw:
        raise DomainValidationError(f"Row {row_index}: '{field_name}' must not be empty.")
    try:
        parsed = Decimal(raw)
    except InvalidOperation as exc:
        raise DomainValidationError(
            f"Row {row_index}: '{field_name}' has invalid decimal value {value!r}."
        ) from exc
    if not parsed.is_finite() or parsed <= Decimal("0"):
        raise DomainValidationError(
            f"Row {row_index}: '{field_name}' must be a finite positive decimal."
        )
    return parsed.quantize(_TWO_DECIMALS, rounding=ROUND_HALF_UP)


def parse_catalog_json(raw_text: str) -> list[CatalogImportRow]:
    """Parse and strictly validate a JSON array of canonical catalog items."""
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise DomainValidationError(f"Invalid JSON catalog file: {exc}") from exc

    if not isinstance(parsed, list):
        raise DomainValidationError("Catalog JSON root must be a JSON array of objects.")

    rows: list[CatalogImportRow] = []
    seen_in_file: set[str] = set()
    for idx, entry in enumerate(parsed, start=1):
        if not isinstance(entry, dict):
            raise DomainValidationError(f"Row {idx}: each catalog entry must be a JSON object.")

        raw_name = entry.get("canonical_name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise DomainValidationError(
                f"Row {idx}: 'canonical_name' must be a non-empty string."
            )
        canonical_name = raw_name.strip()
        normalized = _normalize_name(canonical_name)
        if normalized in seen_in_file:
            continue
        seen_in_file.add(normalized)

        raw_category = entry.get("category")
        if raw_category is not None and not isinstance(raw_category, str):
            raise DomainValidationError(f"Row {idx}: 'category' must be a string or null.")
        category = (
            raw_category.strip()
            if isinstance(raw_category, str) and raw_category.strip()
            else None
        )

        if "suggested_price" not in entry or entry["suggested_price"] is None:
            raise DomainValidationError(f"Row {idx}: 'suggested_price' is required.")
        suggested_price = _parse_strict_decimal_price(
            entry["suggested_price"],
            field_name="suggested_price",
            row_index=idx,
        )

        raw_min = entry.get("min_price")
        min_price = (
            _parse_strict_decimal_price(raw_min, field_name="min_price", row_index=idx)
            if raw_min is not None
            else None
        )
        if min_price is not None and min_price > suggested_price:
            raise DomainValidationError(
                f"Row {idx}: 'min_price' ({min_price}) cannot exceed 'suggested_price' "
                f"({suggested_price})."
            )

        rows.append(
            CatalogImportRow(
                canonical_name=canonical_name,
                category=category,
                suggested_price=suggested_price,
                min_price=min_price,
            )
        )

    return rows


def import_catalog(
    *,
    company_repo: CompanyRepositoryPort,
    catalog_uc: ProductCatalogUseCase,
    ruc: str,
    rows: Sequence[CatalogImportRow],
    update_existing: bool = False,
    dry_run: bool = False,
) -> CatalogImportSummary:
    """Import canonical products into a tenant RUC's effective (own or delegated) catalog."""
    company = company_repo.get_company_by_ruc(ruc.strip())
    if company is None:
        raise ResourceNotFoundError(f"Company with RUC {ruc} not found.")

    effective_company_id = company.effective_catalog_company_id
    delegated_to_ruc: str | None = None
    delegated_to_trade_name: str | None = None
    if effective_company_id != company.id:
        owner = company_repo.get_company_by_id(effective_company_id)
        if owner is not None:
            delegated_to_ruc = owner.profile.ruc
            delegated_to_trade_name = owner.profile.trade_name

    existing_products = catalog_uc.list_active_products(effective_company_id)
    existing_by_norm = {_normalize_name(p.canonical_name): p for p in existing_products}

    created = 0
    updated = 0
    skipped = 0

    for row in rows:
        key = _normalize_name(row.canonical_name)
        existing = existing_by_norm.get(key)
        if existing is not None:
            if update_existing:
                if not dry_run:
                    catalog_uc.update_product(
                        company_id=effective_company_id,
                        product_id=existing.id,
                        canonical_name=existing.canonical_name,
                        category=row.category,
                        suggested_price=row.suggested_price,
                        min_price=row.min_price,
                        is_active=True,
                    )
                updated += 1
            else:
                skipped += 1
        else:
            if not dry_run:
                created_product = catalog_uc.create_product(
                    company_id=effective_company_id,
                    canonical_name=row.canonical_name,
                    category=row.category,
                    suggested_price=row.suggested_price,
                    min_price=row.min_price,
                )
                existing_by_norm[key] = created_product
            created += 1

    return CatalogImportSummary(
        created=created,
        updated=updated,
        skipped=skipped,
        dry_run=dry_run,
        delegated_to_ruc=delegated_to_ruc,
        delegated_to_trade_name=delegated_to_trade_name,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for JSON catalog import."""
    parser = argparse.ArgumentParser(
        description="Idempotently import canonical products from JSON for a Solia tenant RUC.",
    )
    parser.add_argument("--ruc", required=True, help="11-digit target company RUC.")
    parser.add_argument("--file", required=True, type=Path, help="Path to JSON catalog file.")
    parser.add_argument(
        "--update-existing",
        action="store_true",
        help="Update suggested_price, min_price, and category for existing canonical names.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and report planned changes without modifying PostgreSQL.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint for JSON catalog import."""
    args = parse_args(argv)
    catalog_path: Path = args.file
    if not catalog_path.is_file():
        raise SystemExit(f"ERROR: Catalog JSON file not found: {catalog_path}")

    try:
        rows = parse_catalog_json(catalog_path.read_text(encoding="utf-8"))
    except DomainValidationError as exc:
        raise SystemExit(f"ERROR: {exc}") from exc

    settings = load_settings()
    if not settings.database_url:
        raise SystemExit("ERROR: DATABASE_URL is not configured in environment/.env.")

    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    company_repo = SqlAlchemyCompanyRepository(session_factory)
    product_repo = SqlAlchemyProductRepository(session_factory)
    catalog_uc = ProductCatalogUseCase(product_repo, company_repo=company_repo)

    try:
        summary = import_catalog(
            company_repo=company_repo,
            catalog_uc=catalog_uc,
            ruc=args.ruc,
            rows=rows,
            update_existing=bool(args.update_existing),
            dry_run=bool(args.dry_run),
        )
    except (ResourceNotFoundError, DomainValidationError) as exc:
        raise SystemExit(f"ERROR: {exc}") from exc
    finally:
        engine.dispose()

    if summary.delegated_to_ruc is not None:
        print(
            f"NOTICE: RUC {args.ruc.strip()} delegates its catalog to RUC "
            f"{summary.delegated_to_ruc} ('{summary.delegated_to_trade_name}'). "
            "Changes apply to the shared catalog."
        )
    prefix = "[DRY RUN] " if summary.dry_run else ""
    print(
        f"{prefix}Catalog import summary for RUC {args.ruc.strip()}: "
        f"created={summary.created}, updated={summary.updated}, skipped={summary.skipped}"
    )


if __name__ == "__main__":
    main()
