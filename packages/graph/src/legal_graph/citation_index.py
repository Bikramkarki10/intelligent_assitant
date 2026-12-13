"""The lookup structure ``parse`` resolves against, built from the database.

One entry per provision *version*: an address can have several rows over
time, each with its own ``in_force`` range. Built once per published index
snapshot and then used read-only; nothing in it comes from provision text.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import Connection, select

from legal_graph.citation import (
    Address,
    InstrumentEntry,
    MetaStep,
    NodeMeta,
    instrument_aliases,
)
from legal_graph.models import IndexSnapshot, Instrument, ProvisionNode
from legal_graph.tree import PATH_PREFIX

KIND_OF_PREFIX = {prefix: kind for kind, prefix in PATH_PREFIX.items()}
_DIVISION_KINDS = ("part", "chapter")


@dataclass(frozen=True)
class NodeRow:
    id: uuid.UUID
    instrument: str
    path: str
    ordinal: str
    page: int | None
    urn: str
    valid_from: datetime | None
    valid_to: datetime | None


def _start(moment: datetime | None) -> float:
    return moment.timestamp() if moment is not None else float("-inf")


def _label(label: str) -> tuple[str, int, int]:
    prefix = label.rstrip("0123456789_")
    number = label[len(prefix) :]
    value, _, suffix = number.partition("_")
    return KIND_OF_PREFIX[prefix], int(value), int(suffix or 0)


@dataclass
class CitationIndex:
    instruments: dict[str, InstrumentEntry]
    versions: dict[tuple[str, Address], list[NodeMeta]] = field(default_factory=dict)
    _aliases: list[tuple[str, frozenset[str]]] = field(default_factory=list)
    _by_instrument: dict[str, list[Address]] = field(default_factory=dict)
    snapshot: uuid.UUID | None = None
    _by_id: dict[str, NodeMeta] = field(default_factory=dict)
    _by_urn: dict[str, NodeMeta] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for metas in self.versions.values():
            for meta in metas:
                self._by_id[meta.id] = meta
                self._by_urn[meta.urn] = meta

    @classmethod
    def build(
        cls,
        instruments: Iterable[InstrumentEntry],
        rows: Iterable[NodeRow],
        snapshot: uuid.UUID | None = None,
    ) -> "CitationIndex":
        entries = {i.urn: i for i in instruments}
        rows = list(rows)
        raw_at: dict[tuple[str, str], str] = {}
        for row in sorted(rows, key=lambda r: _start(r.valid_from)):
            raw_at[(row.instrument, row.path)] = row.ordinal  # latest version wins
        versions: dict[tuple[str, Address], list[NodeMeta]] = defaultdict(list)
        for row in rows:
            labels = row.path.split(".")
            steps = []
            for depth, label in enumerate(labels):
                kind, value, suffix = _label(label)
                last = depth == len(labels) - 1
                if kind in _DIVISION_KINDS and not last:
                    continue  # chapters are not named in a section's citation
                raw = raw_at.get((row.instrument, ".".join(labels[: depth + 1])), "")
                steps.append(MetaStep(kind, raw, value, suffix))
            meta = NodeMeta(
                id=str(row.id),
                urn=row.urn,
                path=row.path,
                instrument=entries[row.instrument],
                steps=tuple(steps),
                page=row.page,
                valid_from=row.valid_from,
                valid_to=row.valid_to,
            )
            versions[(row.instrument, meta.address)].append(meta)
        alias_urns: dict[str, set[str]] = defaultdict(set)
        for entry in entries.values():
            for alias in instrument_aliases(entry):
                alias_urns[alias].add(entry.urn)
        by_instrument: dict[str, list[Address]] = defaultdict(list)
        for urn, address in versions:
            by_instrument[urn].append(address)
        return cls(
            instruments=entries,
            versions=dict(versions),
            _aliases=sorted(
                ((a, frozenset(u)) for a, u in alias_urns.items() if a),
                key=lambda pair: len(pair[0]),
                reverse=True,
            ),
            _by_instrument=dict(by_instrument),
            snapshot=snapshot,
        )

    # -- CitationIndexLike

    def instrument_urns(self) -> Iterable[str]:
        return self.instruments.keys()

    def aliases(self) -> Sequence[tuple[str, frozenset[str]]]:
        return self._aliases

    def has(self, urn: str, address: Address, as_of: datetime | None) -> bool:
        return self.version(urn, address, as_of) is not None

    def addresses(self, urn: str, as_of: datetime | None) -> Iterable[Address]:
        return [a for a in self._by_instrument.get(urn, ()) if self.has(urn, a, as_of)]

    # -- lookups

    def version(self, urn: str, address: Address, as_of: datetime | None) -> NodeMeta | None:
        """The version in force at ``as_of``; with no date, the latest."""
        found = [m for m in self.versions.get((urn, address), ()) if m.in_force(as_of)]
        if not found:
            return None
        return max(found, key=lambda m: _start(m.valid_from))

    def by_id(self, node_id: str) -> NodeMeta | None:
        return self._by_id.get(node_id)

    def by_urn(self, urn: str) -> NodeMeta | None:
        return self._by_urn.get(urn)

    def lineage(self, meta: NodeMeta, as_of: datetime | None) -> list[NodeMeta]:
        """The ancestors of ``meta`` in force at ``as_of``, nearest first."""
        out = []
        for cut in range(len(meta.steps) - 1, 0, -1):
            found = self.version(meta.instrument.urn, meta.address[:cut], as_of)
            if found is not None:
                out.append(found)
        return out

    def address_at(self, urn: str, path: str) -> Address | None:
        """The citable address of the provision at ``path`` (any version)."""
        for (instrument, address), metas in self.versions.items():
            if instrument == urn and any(m.path == path for m in metas):
                return address
        return None

    def nodes(self) -> list[NodeMeta]:
        return [m for metas in self.versions.values() for m in metas]


def load_index(conn: Connection) -> CitationIndex:
    snapshot = conn.execute(
        select(IndexSnapshot.id).where(IndexSnapshot.status == "published")
    ).scalar_one_or_none()
    instruments = [
        InstrumentEntry(
            urn=r.urn,
            instrument_type=r.instrument_type,
            citation_title_ne=r.citation_title_ne,
            citation_title_en=r.citation_title_en,
            title_ne=r.title_ne,
            title_en=r.title_en,
            number=r.number,
            year_bs=r.year_bs,
        )
        for r in conn.execute(select(Instrument.__table__)).all()
    ]
    rows = conn.execute(
        select(
            ProvisionNode.id,
            Instrument.urn.label("instrument"),
            ProvisionNode.path,
            ProvisionNode.ordinal,
            ProvisionNode.page,
            ProvisionNode.urn,
            ProvisionNode.in_force,
        ).join(Instrument, Instrument.id == ProvisionNode.instrument_id)
    ).all()
    return CitationIndex.build(
        instruments,
        (
            NodeRow(
                id=r.id,
                instrument=r.instrument,
                path=str(r.path),
                ordinal=r.ordinal,
                page=r.page,
                urn=r.urn,
                valid_from=r.in_force.lower,
                valid_to=r.in_force.upper,
            )
            for r in rows
        ),
        snapshot,
    )
