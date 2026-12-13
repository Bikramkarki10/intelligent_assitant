"""Database connection settings."""

import os

from sqlalchemy import Engine, create_engine

DEFAULT_DATABASE_URL = "postgresql+psycopg://legal:legal@localhost:55432/legal"


def database_url() -> str:
    """Return the SQLAlchemy URL from ``DATABASE_URL``, defaulting to the compose stack."""
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or database_url(), pool_pre_ping=True)
