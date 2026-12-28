"""Initial Solia multi-RUC schema: companies, document_series, products, receipts, receipt_items.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("ruc", sa.String(length=11), nullable=False),
        sa.Column("legal_name", sa.String(length=200), nullable=False),
        sa.Column("trade_name", sa.String(length=200), nullable=False),
        sa.Column("ubigeo", sa.String(length=6), nullable=False),
        sa.Column("address", sa.String(length=300), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=False),
        sa.Column("province", sa.String(length=100), nullable=False),
        sa.Column("district", sa.String(length=100), nullable=False),
        sa.Column(
            "address_type_code",
            sa.String(length=4),
            nullable=False,
            server_default="0000",
        ),
        sa.Column("sunat_env", sa.String(length=16), nullable=False, server_default="beta"),
        sa.Column("sol_user", sa.String(length=64), nullable=False),
        sa.Column("sol_password_encrypted", sa.Text(), nullable=False),
        sa.Column("pfx_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("pfx_password_encrypted", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("ruc", name="uq_companies_ruc"),
    )

    op.create_table(
        "document_series",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("document_type", sa.String(length=2), nullable=False),
        sa.Column("series", sa.String(length=4), nullable=False),
        sa.Column("current_correlative", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "company_id",
            "document_type",
            "series",
            name="uq_document_series_company_type_series",
        ),
    )
    op.create_index("ix_document_series_company_id", "document_series", ["company_id"])

    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("canonical_name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("suggested_price", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("min_price", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "company_id",
            "canonical_name",
            name="uq_products_company_canonical_name",
        ),
    )
    op.create_index(
        "ix_products_company_canonical_name",
        "products",
        ["company_id", "canonical_name"],
    )

    op.create_table(
        "receipts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reference_receipt_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("receipts.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("document_type", sa.String(length=2), nullable=False),
        sa.Column("series", sa.String(length=4), nullable=False),
        sa.Column("correlative", sa.Integer(), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("issue_time", sa.Time(), nullable=False),
        sa.Column("customer_id_type", sa.String(length=1), nullable=False),
        sa.Column("customer_id_number", sa.String(length=15), nullable=False),
        sa.Column("customer_legal_name", sa.String(length=200), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="PEN"),
        sa.Column(
            "igv_rate",
            sa.Numeric(precision=5, scale=4),
            nullable=False,
            server_default="0.1800",
        ),
        sa.Column("op_gravada", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("total_igv", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("payable_total", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("digest_value", sa.String(length=128), nullable=True),
        sa.Column("sunat_code", sa.String(length=32), nullable=True),
        sa.Column("sunat_description", sa.Text(), nullable=True),
        sa.Column("sunat_notes_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("reference_document_type", sa.String(length=2), nullable=True),
        sa.Column("reference_series", sa.String(length=4), nullable=True),
        sa.Column("reference_correlative", sa.Integer(), nullable=True),
        sa.Column("credit_note_reason_code", sa.String(length=2), nullable=True),
        sa.Column("credit_note_reason_description", sa.String(length=250), nullable=True),
        sa.Column("xml_storage_path", sa.String(length=500), nullable=True),
        sa.Column("cdr_storage_path", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "company_id",
            "document_type",
            "series",
            "correlative",
            name="uq_receipts_company_type_series_correlative",
        ),
    )
    op.create_index("ix_receipts_company_issue_date", "receipts", ["company_id", "issue_date"])
    op.create_index("ix_receipts_company_status", "receipts", ["company_id", "status"])
    op.create_index("ix_receipts_reference_receipt_id", "receipts", ["reference_receipt_id"])

    op.create_table(
        "receipt_items",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "receipt_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("receipts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=False),
        sa.Column("unit_code", sa.String(length=10), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("unit_value_excl_igv", sa.Numeric(precision=18, scale=10), nullable=False),
        sa.Column("unit_price_incl_igv", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("line_extension_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("igv_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("line_total_amount", sa.Numeric(precision=14, scale=2), nullable=False),
    )
    op.create_index("ix_receipt_items_receipt_id", "receipt_items", ["receipt_id"])


def downgrade() -> None:
    op.drop_index("ix_receipt_items_receipt_id", table_name="receipt_items")
    op.drop_table("receipt_items")

    op.drop_index("ix_receipts_reference_receipt_id", table_name="receipts")
    op.drop_index("ix_receipts_company_status", table_name="receipts")
    op.drop_index("ix_receipts_company_issue_date", table_name="receipts")
    op.drop_table("receipts")

    op.drop_index("ix_products_company_canonical_name", table_name="products")
    op.drop_table("products")

    op.drop_index("ix_document_series_company_id", table_name="document_series")
    op.drop_table("document_series")

    op.drop_table("companies")
