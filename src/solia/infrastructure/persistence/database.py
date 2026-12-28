"""SQLAlchemy 2.0 engine and session factory helpers (Supabase Pooler & SQLite compatible)."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from solia.infrastructure.config import normalize_database_url


def create_db_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Create a configured SQLAlchemy 2.0 Engine with pool_pre_ping enabled."""
    normalized = normalize_database_url(database_url)
    if normalized.startswith("sqlite:///:memory:"):
        return create_engine(
            normalized,
            echo=echo,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    if normalized.startswith("sqlite"):
        return create_engine(
            normalized,
            echo=echo,
            connect_args={"check_same_thread": False},
        )
    return create_engine(
        normalized,
        echo=echo,
        pool_pre_ping=True,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a typed SQLAlchemy 2.0 sessionmaker bound to ``engine``."""
    return sessionmaker(bind=engine, expire_on_commit=False)
