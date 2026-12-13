"""The migration creates the extensions, constraints and indexes it promises,
and round-trips cleanly."""

from collections.abc import Callable

import pytest
from alembic import command
from alembic.config import Config
from legal_graph.db import make_engine
from sqlalchemy import Connection, inspect, text


def test_required_extensions_are_installed(conn: Connection) -> None:
    installed = set(conn.execute(text("SELECT extname FROM pg_extension")).scalars())
    assert {"ltree", "vector", "pg_search", "btree_gist"} <= installed


def test_server_is_postgres_16(conn: Connection) -> None:
    version = conn.execute(text("SHOW server_version_num")).scalar_one()
    assert 160000 <= int(version) < 170000


@pytest.mark.parametrize(
    ("index", "method", "columns"),
    [
        ("ix_provision_node_path", "gist", "(path)"),
        ("ix_provision_node_urn", "btree", "(urn)"),
        ("ix_provision_node_instrument_path", "btree", "(instrument_id, path)"),
        ("ex_provision_node_version_overlap", "gist", "(split_part(urn, '@'::text, 1), in_force)"),
    ],
)
def test_provision_node_indexes(conn: Connection, index: str, method: str, columns: str) -> None:
    definition = conn.execute(
        text(
            "SELECT indexdef FROM pg_indexes WHERE tablename = 'provision_node' AND indexname = :i"
        ),
        {"i": index},
    ).scalar_one()
    assert f"USING {method} {columns}" in definition


def test_provision_node_constraints(conn: Connection) -> None:
    constraints: dict[str, str] = dict(
        conn.execute(
            text(
                "SELECT conname, contype FROM pg_constraint "
                "WHERE conrelid = 'provision_node'::regclass"
            )
        ).all()
    )
    assert constraints["ck_provision_node_kind"] == "c"
    assert constraints["ck_provision_node_status"] == "c"
    assert constraints["ex_provision_node_version_overlap"] == "x"


def test_node_edge_is_unique_per_endpoint_pair_and_type(conn: Connection) -> None:
    uniques = inspect(conn).get_unique_constraints("node_edge")
    assert [u["column_names"] for u in uniques] == [["from_node", "to_node", "edge_type"]]


def test_upgrade_downgrade_upgrade_round_trip(
    scratch_database: Callable[[str], tuple[str, Config]],
) -> None:
    url, cfg = scratch_database("roundtrip")

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    engine = make_engine(url)
    with engine.connect() as connection:
        assert inspect(connection).get_table_names() == ["alembic_version"]
    command.upgrade(cfg, "head")
    with engine.connect() as connection:
        assert set(inspect(connection).get_table_names()) >= {
            "source_document",
            "instrument",
            "provision_node",
            "node_edge",
            "index_snapshot",
        }
    engine.dispose()
