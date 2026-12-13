"""Writing instrument graphs to Postgres and publishing an index snapshot.

``publish_corpus`` is the entry point. In one transaction it:

1. writes each instrument, its nodes, its in-instrument edges, and its
   unresolved/external references as ``graph_exception`` rows;
2. applies repeal / savings / amendment relations. A cited instrument not yet
   in the database gets a stub row so its status can be recorded. Its nodes,
   if any, are never deleted: their status becomes ``saved`` (a savings
   clause covers the repeal) or ``repealed``;
3. resolves references to other instruments (``निर्देशन नं. ६ को बुँदा नं
   १७``) against everything stored; what cannot be resolved is an exception;
4. computes the depth-3 closure for every node and publishes an
   ``index_snapshot`` whose checksum covers every node's text hash.
"""

import hashlib
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, func, insert, select, update
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.dialects.postgresql import insert as pg_insert

from legal_graph.build import InstrumentGraph
from legal_graph.closure import closure
from legal_graph.models import (
    GraphException,
    IndexSnapshot,
    Instrument,
    InstrumentEdge,
    NodeClosure,
    NodeEdge,
    ProvisionNode,
)
from legal_graph.ordinals import parse_ordinal
from legal_graph.references import year_of
from legal_graph.tree import PATH_PREFIX
from legal_graph.vocab import CLOSURE_EDGE_TYPES, INSTRUMENT_RANKS


@dataclass(frozen=True)
class UrnScheme:
    """How a citation in running text becomes an instrument URN."""

    directive: Callable[[int, int], str]
    """(number, Bikram Sambat year) → URN."""
    act: Callable[[str, int], str]
    """(title, Bikram Sambat year) → URN."""


@dataclass(frozen=True)
class Persisted:
    graph: InstrumentGraph
    instrument_id: uuid.UUID
    node_ids: dict[str, uuid.UUID]


# ------------------------------------------------------------------ write


def persist_instrument(
    conn: Connection,
    graph: InstrumentGraph,
    *,
    source_document_id: uuid.UUID | None,
    in_force_from: datetime,
    jurisdiction_tier: str = "federal",
) -> Persisted:
    """Write one version of an instrument.

    The first version inserts every provision, in force from ``in_force_from``.
    A later version (a consolidated text after an amendment) compares each
    provision with the one in force at the same path:

    * same kind and same text: the row is kept; it stays in force;
    * changed: the old row's ``in_force`` ends at ``in_force_from`` and its
      status becomes ``amended``; a new row ``…@<version>`` starts there;
    * gone from the new text: the old row ends there and becomes ``repealed``.

    Nothing is deleted, so a citation resolved "as of" an earlier date still
    finds the provision that was in force then.
    """
    instrument_id, status = _upsert_instrument(conn, graph, source_document_id, jurisdiction_tier)
    node_status = status if status in ("saved", "repealed") else "in_force"
    current = {
        row.path: row
        for row in conn.execute(
            select(
                ProvisionNode.id, ProvisionNode.path, ProvisionNode.kind, ProvisionNode.text_sha256
            )
            .where(ProvisionNode.instrument_id == instrument_id)
            .where(func.upper_inf(ProvisionNode.in_force))
        )
    }
    text_column = "text_en" if graph.meta.language == "en" else "text_ne"
    node_ids: dict[str, uuid.UUID] = {}
    for node in graph.nodes:  # pre-order: a parent is written before its children
        old = current.pop(node.path, None)
        if old is not None and old.kind == node.kind and old.text_sha256 == node.text_sha256:
            node_ids[node.path] = old.id
            continue
        if old is not None:
            _close(conn, old.id, in_force_from, "amended")
        node_ids[node.path] = conn.execute(
            insert(ProvisionNode)
            .values(
                urn=node.urn,
                instrument_id=instrument_id,
                parent_id=node_ids[node.parent] if node.parent else None,
                path=node.path,
                kind=node.kind,
                ordinal=node.ordinal,
                ordinal_normalised=node.ordinal_normalised,
                citation_label_ne=node.citation_label_ne,
                citation_label_en=node.citation_label_en,
                in_force=Range(in_force_from, None, bounds="[)"),
                status=node_status,
                deferred_to_rules=node.deferred_to_rules,
                source_document_id=source_document_id,
                page=node.page,
                bbox={"boxes": node.bbox},
                text_sha256=node.text_sha256,
                **{text_column: node.text},
            )
            .returning(ProvisionNode.id)
        ).scalar_one()
    for gone in current.values():
        _close(conn, gone.id, in_force_from, "repealed")
    if graph.edges:
        conn.execute(
            pg_insert(NodeEdge)
            .values(
                [
                    {
                        "from_node": node_ids[e.from_path],
                        "to_node": node_ids[e.to_path],
                        "edge_type": e.edge_type,
                        "note": e.note,
                    }
                    for e in graph.edges
                ]
            )
            .on_conflict_do_nothing(constraint="uq_node_edge_from_to_type")
        )
    for exc in graph.exceptions:
        _exception(
            conn,
            instrument_id,
            node_ids.get(exc.node_path or ""),
            exc.kind,
            exc.surface,
            exc.detail,
        )
    return Persisted(graph, instrument_id, node_ids)


def _upsert_instrument(
    conn: Connection,
    graph: InstrumentGraph,
    source_document_id: uuid.UUID | None,
    jurisdiction_tier: str,
) -> tuple[uuid.UUID, str]:
    meta = graph.meta
    values = {
        "instrument_type": meta.instrument_type,
        "title_ne": meta.title_ne,
        "title_en": meta.title_en,
        "year_bs": meta.year_bs,
        "number": meta.number,
        "citation_title_ne": meta.citation_title_ne or meta.title_ne,
        "citation_title_en": meta.citation_title_en or meta.title_en,
        "jurisdiction_tier": jurisdiction_tier,
        "instrument_rank": INSTRUMENT_RANKS.get(meta.instrument_type, 9),
        "source_document_id": source_document_id,
    }
    existing = conn.execute(
        select(Instrument.id, Instrument.status).where(Instrument.urn == meta.urn)
    ).first()
    if existing is None:
        instrument_id = conn.execute(
            insert(Instrument)
            .values(urn=meta.urn, status="in_force", **values)
            .returning(Instrument.id)
        ).scalar_one()
        return instrument_id, "in_force"
    # an earlier version, or a stub created when another instrument repealed this one
    conn.execute(update(Instrument).where(Instrument.id == existing.id).values(**values))
    return existing.id, existing.status


def _close(conn: Connection, node_id: uuid.UUID, at: datetime, status: str) -> None:
    conn.execute(
        update(ProvisionNode)
        .where(ProvisionNode.id == node_id)
        .values(
            in_force=func.tstzrange(func.lower(ProvisionNode.in_force), at, "[)"),
            status=status,
        )
    )


def _exception(
    conn: Connection,
    instrument_id: uuid.UUID,
    node_id: uuid.UUID | None,
    kind: str,
    surface: str,
    detail: str,
) -> None:
    conn.execute(
        insert(GraphException).values(
            instrument_id=instrument_id, node_id=node_id, kind=kind, surface=surface, detail=detail
        )
    )


def _instrument_edge(
    conn: Connection,
    source: uuid.UUID,
    target: uuid.UUID,
    edge_type: str,
    node: uuid.UUID | None,
    note: str | None = None,
) -> None:
    exists = conn.execute(
        select(InstrumentEdge.id).where(
            InstrumentEdge.from_instrument == source,
            InstrumentEdge.to_instrument == target,
            InstrumentEdge.edge_type == edge_type,
        )
    ).first()
    if exists is None:
        conn.execute(
            insert(InstrumentEdge).values(
                from_instrument=source,
                to_instrument=target,
                edge_type=edge_type,
                source_node=node,
                note=note,
            )
        )


# ------------------------------------------------------------------ relations


def _citation_urn(
    citation: dict[str, object], urns: UrnScheme, default_year: int | None
) -> str | None:
    year = citation.get("year") or default_year
    if not isinstance(year, int):
        return None
    if citation["kind"] == "directive" and isinstance(citation.get("number"), int):
        return urns.directive(citation["number"], year)  # type: ignore[arg-type]
    if citation["kind"] == "act" and isinstance(citation.get("title"), str):
        return urns.act(citation["title"], year)  # type: ignore[arg-type]
    return None


def _find_or_stub(conn: Connection, urn: str, citation: dict[str, object]) -> uuid.UUID:
    found = conn.execute(select(Instrument.id).where(Instrument.urn == urn)).scalar_one_or_none()
    if found is not None:
        return found
    kind = str(citation["kind"])
    year = citation.get("year")
    return conn.execute(
        insert(Instrument)
        .values(
            urn=urn,
            instrument_type=kind,
            title_ne=str(citation.get("title") or citation.get("surface")),
            year_bs=year if isinstance(year, int) else None,
            number=citation.get("number") if isinstance(citation.get("number"), int) else None,
            jurisdiction_tier="federal",
            instrument_rank=INSTRUMENT_RANKS.get(kind, 9),
            status="in_force",
        )
        .returning(Instrument.id)
    ).scalar_one()


def apply_relations(conn: Connection, persisted: Persisted, urns: UrnScheme) -> None:
    graph = persisted.graph
    this = persisted.instrument_id
    saved: set[uuid.UUID] = set()
    repealed: set[uuid.UUID] = set()
    for relation in graph.relations:
        node = persisted.node_ids[relation.source_path]
        urn = _citation_urn(relation.citation, urns, graph.meta.year_bs)
        if urn is None:
            _exception(
                conn,
                this,
                node,
                "unresolved_instrument",
                str(relation.citation["surface"]),
                f"no URN for the instrument this {relation.edge_type} provision cites",
            )
            continue
        other = _find_or_stub(conn, urn, relation.citation)
        if relation.edge_type == "repeals":
            _instrument_edge(conn, this, other, "repeals", node)
            repealed.add(other)
        elif relation.edge_type == "amends":
            _instrument_edge(conn, this, other, "amends", node)
        else:
            _instrument_edge(conn, other, this, "saved_by", node)
            saved.add(other)
    for other in repealed | saved:
        status = "saved" if other in saved else "repealed"
        current = conn.execute(select(Instrument.status).where(Instrument.id == other)).scalar_one()
        if current == "saved":
            status = "saved"  # a later repeal without savings does not undo a saving
        conn.execute(
            update(Instrument)
            .where(Instrument.id == other)
            .values(status=status, repealed_by_instrument_id=this)
        )
        # nothing is deleted: the repealed instrument's provisions stay, marked
        conn.execute(
            update(ProvisionNode).where(ProvisionNode.instrument_id == other).values(status=status)
        )


# ------------------------------------------------------------------ cross-instrument


def _lquery(steps: Sequence[Sequence[object]]) -> str:
    labels = []
    for level, raw in steps:
        ordinal = parse_ordinal(str(raw))
        if ordinal is None:
            return ""
        label = f"{PATH_PREFIX[str(level)]}{ordinal.value}"
        labels.append(label + (f"_{ordinal.suffix}" if ordinal.suffix else ""))
    return "*." + ".".join(labels)


def link_cross_references(conn: Connection, persisted: Persisted, urns: UrnScheme) -> None:
    graph = persisted.graph
    this = persisted.instrument_id
    for ref in graph.references:
        if ref.status != "cross_instrument" or ref.target_instrument is None:
            continue
        node = persisted.node_ids[ref.from_path]
        target = ref.target_instrument
        year_text = target.get("year")
        year = year_of(parse_ordinal(year_text)) if isinstance(year_text, str) else None
        urn = urns.directive(int(target["number"]), year or graph.meta.year_bs or 0)
        other = conn.execute(
            select(Instrument.id).where(Instrument.urn == urn)
        ).scalar_one_or_none()
        if other is None:
            _exception(
                conn, this, node, "unresolved_reference", ref.surface, f"{urn} is not in the corpus"
            )
            continue
        steps = target.get("steps") or []
        if not steps:
            if other != this:
                _instrument_edge(conn, this, other, "refers_to", node)
            continue
        query = _lquery(steps)
        found = (
            conn.execute(
                select(ProvisionNode.id)
                .where(ProvisionNode.instrument_id == other)
                .where(ProvisionNode.path.op("~")(query))
            )
            .scalars()
            .all()
            if query
            else []
        )
        if len(found) != 1:
            _exception(
                conn,
                this,
                node,
                "unresolved_reference",
                ref.surface,
                f"{len(found)} provisions match {steps} in {urn}",
            )
            continue
        exists = conn.execute(
            select(NodeEdge.id).where(
                NodeEdge.from_node == node,
                NodeEdge.to_node == found[0],
                NodeEdge.edge_type == "refers_to",
            )
        ).first()
        if exists is None:
            conn.execute(
                insert(NodeEdge).values(from_node=node, to_node=found[0], edge_type="refers_to")
            )


# ------------------------------------------------------------------ snapshot


def graph_checksum(pairs: Sequence[tuple[str, str | None]]) -> str:
    """SHA-256 over ``urn<TAB>text_sha256<LF>`` for every node, sorted by URN."""
    digest = hashlib.sha256()
    for urn, text_hash in sorted(pairs):
        digest.update(f"{urn}\t{text_hash or ''}\n".encode())
    return digest.hexdigest()


def publish_snapshot(conn: Connection) -> uuid.UUID:
    snapshot = conn.execute(
        insert(IndexSnapshot).values(status="building").returning(IndexSnapshot.id)
    ).scalar_one()
    nodes = conn.execute(
        select(ProvisionNode.id, ProvisionNode.urn, ProvisionNode.text_sha256)
    ).all()
    edges = conn.execute(
        select(NodeEdge.from_node, NodeEdge.to_node, NodeEdge.edge_type).where(
            NodeEdge.edge_type.in_(CLOSURE_EDGE_TYPES)
        )
    ).all()
    reach = closure([n.id for n in nodes], [(e[0], e[1], e[2]) for e in edges])
    rows = [
        {"snapshot_id": snapshot, "node_id": node, "reachable_id": other, "depth": depth}
        for node, reachable in reach.items()
        for other, depth in reachable.items()
    ]
    if rows:
        conn.execute(insert(NodeClosure), rows)
    conn.execute(
        update(IndexSnapshot).where(IndexSnapshot.status == "published").values(status="superseded")
    )
    conn.execute(
        update(IndexSnapshot)
        .where(IndexSnapshot.id == snapshot)
        .values(
            status="published",
            graph_checksum=graph_checksum([(n.urn, n.text_sha256) for n in nodes]),
            node_count=len(nodes),
            closure_count=len(rows),
        )
    )
    return snapshot


def publish_corpus(
    conn: Connection,
    graphs: Sequence[InstrumentGraph],
    *,
    urns: UrnScheme,
    source_document_id: uuid.UUID | None,
    in_force_from: datetime,
) -> uuid.UUID:
    persisted = [
        persist_instrument(
            conn, g, source_document_id=source_document_id, in_force_from=in_force_from
        )
        for g in graphs
    ]
    for p in persisted:
        apply_relations(conn, p, urns)
    for p in persisted:
        link_cross_references(conn, p, urns)
    return publish_snapshot(conn)
