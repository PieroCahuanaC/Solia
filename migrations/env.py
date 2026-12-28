"""Alembic migration environment reading DATABASE_URL dynamically from .env / env."""

from logging.config import fileConfig

from alembic import context

from solia.infrastructure.config import load_settings
from solia.infrastructure.persistence.database import create_db_engine
from solia.infrastructure.persistence.orm_models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_database_url() -> str:
    configured = config.get_main_option("sqlalchemy.url")
    if configured and configured.strip():
        return configured.strip()
    settings = load_settings()
    if not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is not set. Configure DATABASE_URL in .env or environment before "
            "running Alembic migrations."
        )
    return settings.database_url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode without opening a live DB connection."""
    url = _resolve_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode using SQLAlchemy 2.0 Engine."""
    url = _resolve_database_url()
    connectable = create_db_engine(url)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
