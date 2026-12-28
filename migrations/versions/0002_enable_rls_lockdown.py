"""Enable PostgreSQL Row-Level Security (RLS) lockdown on all Supabase public tables.

Revision ID: 0002_enable_rls_lockdown
Revises: 0001_initial_schema
Create Date: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_enable_rls_lockdown"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LOCKED_TABLES: tuple[str, ...] = (
    "companies",
    "document_series",
    "products",
    "receipts",
    "receipt_items",
    "alembic_version",
)


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table_name in _LOCKED_TABLES:
        op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY;")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for table_name in _LOCKED_TABLES:
        op.execute(f"ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY;")
