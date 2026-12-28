"""SQLAlchemy 2.0 persistence adapters for Supabase PostgreSQL and SQLite tests."""

from solia.infrastructure.persistence.database import create_db_engine, create_session_factory
from solia.infrastructure.persistence.orm_models import (
    Base,
    CompanyORM,
    DocumentSeriesORM,
    ProductORM,
    ReceiptItemORM,
    ReceiptORM,
)
from solia.infrastructure.persistence.repositories import (
    SqlAlchemyCompanyRepository,
    SqlAlchemyProductRepository,
    SqlAlchemyReceiptRepository,
)

__all__ = [
    "Base",
    "CompanyORM",
    "DocumentSeriesORM",
    "ProductORM",
    "ReceiptItemORM",
    "ReceiptORM",
    "SqlAlchemyCompanyRepository",
    "SqlAlchemyProductRepository",
    "SqlAlchemyReceiptRepository",
    "create_db_engine",
    "create_session_factory",
]
