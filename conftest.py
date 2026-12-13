"""Shared fixtures.

Database tests run against a scratch database ``<name>_test`` on the server in
``DATABASE_URL``. It is dropped and recreated once per session and brought to
``head`` with Alembic, so every test exercises the real migration.
"""

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from legal_graph.build import InstrumentGraph
from legal_graph.corpus import NRB_PDF, nrb_graphs
from legal_graph.db import database_url, make_engine
from sqlalchemy import Connection, Engine, make_url, text

REPO_ROOT = Path(__file__).resolve().parent
# OCR model downloaded by `make ocr-data`; an explicit setting wins.
os.environ.setdefault("INGEST_TESSDATA_DIR", str(REPO_ROOT / ".tessdata"))


def alembic_config(url: str) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["database_url"] = url
    cfg.attributes["configure_logging"] = False
    return cfg


def recreate_database(name: str) -> str:
    """Drop and create database ``name`` on the configured server; return its URL."""
    base = make_url(database_url())
    admin = make_engine(base.render_as_string(hide_password=False))
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    return base.set(database=name).render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def test_database_url() -> str:
    name = f"{make_url(database_url()).database}_test"
    url = recreate_database(name)
    command.upgrade(alembic_config(url), "head")
    return url


@pytest.fixture(scope="session")
def scratch_database() -> Callable[[str], tuple[str, Config]]:
    """Factory: create an empty database with this suffix; return (url, alembic config)."""

    def make(suffix: str) -> tuple[str, Config]:
        url = recreate_database(f"{make_url(database_url()).database}_{suffix}")
        return url, alembic_config(url)

    return make


@pytest.fixture(scope="session")
def engine(test_database_url: str) -> Iterator[Engine]:
    eng = make_engine(test_database_url)
    yield eng
    eng.dispose()


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    """A connection inside a transaction that is rolled back after the test."""
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture(scope="session")
def nrb_directives() -> list[InstrumentGraph]:
    """Every directive of the NRB compilation, parsed from its PDF (about 40 s)."""
    return nrb_graphs((REPO_ROOT / "packages" / "graph" / "tests" / NRB_PDF).read_bytes())


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    # A package with no invariant tests of its own (``pytest -m invariant
    # packages/ingest``) is a pass, not "no tests collected" (exit 5).
    only_invariants = session.config.option.markexpr == "invariant"
    if only_invariants and exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
        session.exitstatus = pytest.ExitCode.OK
