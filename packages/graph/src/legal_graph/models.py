"""SQLAlchemy 2.0 ORM mapping of the schema created by the Alembic migrations.

Constraints (CHECKs, the exclusion constraint, indexes) live in the migration;
this module only maps columns so application code can query them.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSTZRANGE, UUID, Range
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import UserDefinedType


class Ltree(UserDefinedType[str]):
    """PostgreSQL ``ltree`` (contrib extension); values are dotted label paths."""

    cache_ok = True

    def get_col_spec(self, **_kw: object) -> str:
        return "LTREE"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


class Base(DeclarativeBase):
    pass


class SourceDocument(Base):
    __tablename__ = "source_document"

    id: Mapped[uuid.UUID] = _uuid_pk()
    sha256: Mapped[str] = mapped_column(Text, unique=True)
    storage_uri: Mapped[str | None] = mapped_column(Text)
    source_authority: Mapped[str | None] = mapped_column(Text)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    page_count: Mapped[int | None] = mapped_column(Integer)
    original_filename: Mapped[str | None] = mapped_column(Text)


class Instrument(Base):
    __tablename__ = "instrument"

    id: Mapped[uuid.UUID] = _uuid_pk()
    urn: Mapped[str] = mapped_column(Text, unique=True)
    instrument_type: Mapped[str] = mapped_column(Text)
    title_ne: Mapped[str | None] = mapped_column(Text)
    title_en: Mapped[str | None] = mapped_column(Text)
    year_bs: Mapped[int | None] = mapped_column(Integer)
    year_ad: Mapped[int | None] = mapped_column(Integer)
    jurisdiction_tier: Mapped[str] = mapped_column(Text)
    instrument_rank: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_document.id"))
    enacted_on: Mapped[date | None] = mapped_column(Date)
    repealed_on: Mapped[date | None] = mapped_column(Date)
    repealed_by_instrument_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("instrument.id"))
    citation_title_ne: Mapped[str | None] = mapped_column(Text)
    citation_title_en: Mapped[str | None] = mapped_column(Text)
    number: Mapped[int | None] = mapped_column(Integer)


class ProvisionNode(Base):
    __tablename__ = "provision_node"

    id: Mapped[uuid.UUID] = _uuid_pk()
    urn: Mapped[str] = mapped_column(Text, unique=True)
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instrument.id"))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("provision_node.id"))
    path: Mapped[str] = mapped_column(Ltree())
    kind: Mapped[str] = mapped_column(Text)
    ordinal: Mapped[str] = mapped_column(Text)
    ordinal_normalised: Mapped[int | None] = mapped_column(Integer)
    citation_label_ne: Mapped[str | None] = mapped_column(Text)
    citation_label_en: Mapped[str | None] = mapped_column(Text)
    text_ne: Mapped[str | None] = mapped_column(Text)
    text_en: Mapped[str | None] = mapped_column(Text)
    in_force: Mapped[Range[datetime]] = mapped_column(TSTZRANGE)
    status: Mapped[str] = mapped_column(Text)
    deferred_to_rules: Mapped[bool | None] = mapped_column(Boolean, server_default=text("false"))
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_document.id"))
    page: Mapped[int | None] = mapped_column(Integer)
    bbox: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    text_sha256: Mapped[str | None] = mapped_column(Text)
    gap_confirmed: Mapped[bool | None] = mapped_column(Boolean, server_default=text("false"))
    review_state: Mapped[str | None] = mapped_column(Text, server_default=text("'unreviewed'"))


class NodeEdge(Base):
    __tablename__ = "node_edge"
    __table_args__ = (UniqueConstraint("from_node", "to_node", "edge_type"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    from_node: Mapped[uuid.UUID] = mapped_column(ForeignKey("provision_node.id"))
    to_node: Mapped[uuid.UUID] = mapped_column(ForeignKey("provision_node.id"))
    edge_type: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)


class IndexSnapshot(Base):
    __tablename__ = "index_snapshot"

    id: Mapped[uuid.UUID] = _uuid_pk()
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    graph_checksum: Mapped[str | None] = mapped_column(Text)
    embedding_model: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    node_count: Mapped[int | None] = mapped_column(Integer)
    closure_count: Mapped[int | None] = mapped_column(Integer)


class InstrumentEdge(Base):
    __tablename__ = "instrument_edge"
    __table_args__ = (UniqueConstraint("from_instrument", "to_instrument", "edge_type"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    from_instrument: Mapped[uuid.UUID] = mapped_column(ForeignKey("instrument.id"))
    to_instrument: Mapped[uuid.UUID] = mapped_column(ForeignKey("instrument.id"))
    edge_type: Mapped[str] = mapped_column(Text)
    source_node: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("provision_node.id"))
    note: Mapped[str | None] = mapped_column(Text)


class GraphException(Base):
    __tablename__ = "graph_exception"

    id: Mapped[uuid.UUID] = _uuid_pk()
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instrument.id"))
    node_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("provision_node.id"))
    kind: Mapped[str] = mapped_column(Text)
    surface: Mapped[str] = mapped_column(Text)
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class NodeClosure(Base):
    __tablename__ = "node_closure"

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("index_snapshot.id"), primary_key=True
    )
    node_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("provision_node.id"), primary_key=True)
    reachable_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("provision_node.id"), primary_key=True
    )
    depth: Mapped[int] = mapped_column(SmallInteger)
