"""Database-enforced constraints on ``provision_node``.

Every assertion is about the database rejecting bad rows: inserts go through
SQLAlchemy Core with no application-side validation in between, and each
failure is pinned to the named constraint from the migration.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import psycopg.errors
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from legal_graph.models import Instrument, ProvisionNode
from legal_graph.vocab import PROVISION_KINDS, PROVISION_STATUSES
from sqlalchemy import Connection, Engine, insert
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError

OVERLAP = "ex_provision_node_version_overlap"
KIND_CHECK = "ck_provision_node_kind"
STATUS_CHECK = "ck_provision_node_status"

ALWAYS: Range[datetime] = Range(None, None)


# ------------------------------------------------------------------ helpers


def utc(year: int, month: int = 1, day: int = 1) -> datetime:
    return datetime(year, month, day, tzinfo=UTC)


def add_instrument(conn: Connection) -> uuid.UUID:
    return conn.execute(
        insert(Instrument)
        .values(
            urn=f"urn:test:act:{uuid.uuid4()}",
            instrument_type="act",
            jurisdiction_tier="federal",
            instrument_rank=1,
            status="in_force",
        )
        .returning(Instrument.id)
    ).scalar_one()


def add_provision(
    conn: Connection, instrument_id: uuid.UUID, urn: str, **overrides: object
) -> uuid.UUID:
    """Insert a valid, always-in-force section; ``overrides`` replace any column."""
    values: dict[str, object] = {
        "urn": urn,
        "instrument_id": instrument_id,
        "path": "act.sec_1",
        "kind": "section",
        "ordinal": "1",
        "in_force": ALWAYS,
        "status": "in_force",
        **overrides,
    }
    return conn.execute(
        insert(ProvisionNode).values(**values).returning(ProvisionNode.id)
    ).scalar_one()


def violated_constraint(exc: IntegrityError) -> str | None:
    assert isinstance(exc.orig, psycopg.errors.IntegrityError)
    return exc.orig.diag.constraint_name


def insert_or_error(
    connection: Connection, insert_row: Callable[[], object]
) -> IntegrityError | None:
    """Run ``insert_row`` in a savepoint; return the IntegrityError it raised, if any."""
    savepoint = connection.begin_nested()
    try:
        insert_row()
    except IntegrityError as exc:
        savepoint.rollback()
        return exc
    savepoint.commit()
    return None


@pytest.fixture
def instrument_id(conn: Connection) -> uuid.UUID:
    return add_instrument(conn)


# ------------------------------------------------ overlapping in-force versions


def test_overlapping_versions_of_one_provision_are_rejected(
    conn: Connection, instrument_id: uuid.UUID
) -> None:
    add_provision(conn, instrument_id, "urn:p:s1@v1", in_force=Range(utc(2000), utc(2010)))
    with pytest.raises(IntegrityError) as exc:
        add_provision(conn, instrument_id, "urn:p:s1@v2", in_force=Range(utc(2005), None))
    assert isinstance(exc.value.orig, psycopg.errors.ExclusionViolation)
    assert violated_constraint(exc.value) == OVERLAP


def test_consecutive_versions_of_one_provision_are_accepted(
    conn: Connection, instrument_id: uuid.UUID
) -> None:
    # Half-open ranges: v1 ends exactly where v2 begins.
    add_provision(conn, instrument_id, "urn:p:s1@v1", in_force=Range(utc(2000), utc(2010)))
    add_provision(conn, instrument_id, "urn:p:s1@v2", in_force=Range(utc(2010), None))


def test_overlapping_ranges_of_different_provisions_are_accepted(
    conn: Connection, instrument_id: uuid.UUID
) -> None:
    add_provision(conn, instrument_id, "urn:p:s1@v1")
    add_provision(conn, instrument_id, "urn:p:s2@v1")


def test_unversioned_urn_conflicts_with_its_versions(
    conn: Connection, instrument_id: uuid.UUID
) -> None:
    add_provision(conn, instrument_id, "urn:p:s1")
    with pytest.raises(IntegrityError) as exc:
        add_provision(conn, instrument_id, "urn:p:s1@v2")
    assert violated_constraint(exc.value) == OVERLAP


BOUNDS = st.sampled_from(["[)", "[]", "(]", "()"])
INSTANTS = st.datetimes(
    min_value=datetime(1900, 1, 1), max_value=datetime(2100, 1, 1), timezones=st.just(UTC)
)
# Few distinct instants so that touching and equal endpoints are common.
POINTS = st.sampled_from([utc(1990), utc(2000), utc(2000, 6), utc(2010)]) | INSTANTS


@st.composite
def tstz_ranges(draw: st.DrawFn) -> Range[datetime]:
    lower = draw(st.none() | POINTS)
    upper = draw(st.none() | POINTS)
    if lower is not None and upper is not None and lower > upper:
        lower, upper = upper, lower
    return Range(lower, upper, bounds=draw(BOUNDS))  # type: ignore[arg-type]


def _starts_before_end(
    lower: datetime | None, lower_inc: bool, upper: datetime | None, upper_inc: bool
) -> bool:
    if lower is None or upper is None:
        return True
    return lower < upper or (lower == upper and lower_inc and upper_inc)


def _is_empty(r: Range[datetime]) -> bool:
    return not _starts_before_end(r.lower, r.lower_inc, r.upper, r.upper_inc)


def overlaps(a: Range[datetime], b: Range[datetime]) -> bool:
    """Reference model of tstzrange ``&&``, written independently of Postgres."""
    if _is_empty(a) or _is_empty(b):
        return False
    return _starts_before_end(a.lower, a.lower_inc, b.upper, b.upper_inc) and _starts_before_end(
        b.lower, b.lower_inc, a.upper, a.upper_inc
    )


@settings(max_examples=300, deadline=None)
@given(first=tstz_ranges(), second=tstz_ranges())
def test_database_rejects_exactly_the_overlapping_version_pairs(
    engine: Engine, first: Range[datetime], second: Range[datetime]
) -> None:
    with engine.connect() as connection, connection.begin() as tx:
        inst = add_instrument(connection)
        add_provision(connection, inst, "urn:p:prop@v1", in_force=first)
        error = insert_or_error(
            connection, lambda: add_provision(connection, inst, "urn:p:prop@v2", in_force=second)
        )
        tx.rollback()
    assert (error is not None) == overlaps(first, second), (first, second)
    if error is not None:
        assert violated_constraint(error) == OVERLAP


# ------------------------------------------------------------ kind / status


@pytest.mark.parametrize("kind", PROVISION_KINDS)
def test_every_allowed_kind_is_accepted(
    conn: Connection, instrument_id: uuid.UUID, kind: str
) -> None:
    add_provision(conn, instrument_id, f"urn:p:{kind}@v1", kind=kind)


@pytest.mark.parametrize("status", PROVISION_STATUSES)
def test_every_allowed_status_is_accepted(
    conn: Connection, instrument_id: uuid.UUID, status: str
) -> None:
    add_provision(conn, instrument_id, f"urn:p:{status}@v1", status=status)


@pytest.mark.parametrize("kind", ["article", "Section", "section ", ""])
def test_invalid_kind_is_rejected(conn: Connection, instrument_id: uuid.UUID, kind: str) -> None:
    with pytest.raises(IntegrityError) as exc:
        add_provision(conn, instrument_id, "urn:p:bad@v1", kind=kind)
    assert isinstance(exc.value.orig, psycopg.errors.CheckViolation)
    assert violated_constraint(exc.value) == KIND_CHECK


@pytest.mark.parametrize("status", ["active", "In_Force", "draft", ""])
def test_invalid_status_is_rejected(
    conn: Connection, instrument_id: uuid.UUID, status: str
) -> None:
    with pytest.raises(IntegrityError) as exc:
        add_provision(conn, instrument_id, "urn:p:bad@v1", status=status)
    assert isinstance(exc.value.orig, psycopg.errors.CheckViolation)
    assert violated_constraint(exc.value) == STATUS_CHECK


# Postgres text cannot hold NUL; surrogates cannot be UTF-8 encoded.
PG_TEXT = st.text(alphabet=st.characters(exclude_characters="\x00", exclude_categories=["Cs"]))


@settings(max_examples=100, deadline=None)
@given(column=st.sampled_from(["kind", "status"]), value=PG_TEXT)
def test_any_value_outside_the_vocabulary_is_rejected(
    engine: Engine, column: str, value: str
) -> None:
    allowed = PROVISION_KINDS if column == "kind" else PROVISION_STATUSES
    with engine.connect() as connection, connection.begin() as tx:
        inst = add_instrument(connection)
        error = insert_or_error(
            connection, lambda: add_provision(connection, inst, "urn:p:prop@v1", **{column: value})
        )
        tx.rollback()
    assert (error is None) == (value in allowed), value
    if error is not None:
        assert violated_constraint(error) == (KIND_CHECK if column == "kind" else STATUS_CHECK)
