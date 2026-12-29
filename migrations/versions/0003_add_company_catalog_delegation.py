"""Add nullable companies.catalog_company_id for shared multi-RUC product catalog delegation.

Revision ID: 0003_add_company_catalog_delegation
Revises: 0002_enable_rls_lockdown
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_add_company_catalog_delegation"
down_revision: str | None = "0002_enable_rls_lockdown"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("companies") as batch_op:
        batch_op.add_column(
            sa.Column("catalog_company_id", sa.Uuid(as_uuid=True), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_companies_catalog_company_id",
            "companies",
            ["catalog_company_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_check_constraint(
            "ck_companies_no_self_catalog_delegation",
            "catalog_company_id IS NULL OR catalog_company_id <> id",
        )
        batch_op.create_index("ix_companies_catalog_company_id", ["catalog_company_id"])


def downgrade() -> None:
    with op.batch_alter_table("companies") as batch_op:
        batch_op.drop_index("ix_companies_catalog_company_id")
        batch_op.drop_constraint("ck_companies_no_self_catalog_delegation", type_="check")
        batch_op.drop_constraint("fk_companies_catalog_company_id", type_="foreignkey")
        batch_op.drop_column("catalog_company_id")
