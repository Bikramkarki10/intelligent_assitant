"""``resolve``: citation string → the provision in force, its closure, its anchor.

A lookup over precomputed data: the citation index (built from the database)
and the closure of the published index snapshot. No model is called; the
module imports nothing that could call one.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, and_, or_, select

from legal_graph.citation import (
    Ambiguous,
    Context,
    NodeMeta,
    NodeRef,
    Unresolved,
    format,
    parse,
)
from legal_graph.citation_index import CitationIndex
from legal_graph.models import NodeClosure, NodeEdge, ProvisionNode, SourceDocument

CATEGORY_OF_EDGE = {
    "proviso_of": "provisos",
    "explanation_of": "explanations",
    "exception_to": "exceptions",
    "penalty_for": "penalties",
    "schedule_of": "schedules",
    "defines": "definitions",
}
CATEGORIES = (*CATEGORY_OF_EDGE.values(), "references", "context")


@dataclass(frozen=True)
class ClosureNode:
    id: str
    urn: str
    kind: str
    citation: str
    depth: int
    page: int | None


@dataclass(frozen=True)
class SourceAnchor:
    document_id: str | None
    sha256: str | None
    storage_uri: str | None
    filename: str | None
    page: int | None
    boxes: list[list[float]]


@dataclass(frozen=True)
class ResolvedCitation:
    query: str
    as_of: datetime
    node_id: str
    urn: str
    instrument: str
    kind: str
    status: str
    in_force_from: datetime | None
    in_force_to: datetime | None
    citation: dict[str, dict[str, str]]
    """``citation[lang][style]`` for every language and style."""
    text: str | None
    anchor: SourceAnchor
    closure: dict[str, list[ClosureNode]] = field(default_factory=dict)
    snapshot_id: str | None = None


def resolve(
    conn: Connection,
    index: CitationIndex,
    citation: str,
    *,
    as_of: datetime | None = None,
    instrument: str | None = None,
    from_urn: str | None = None,
) -> ResolvedCitation | Ambiguous | Unresolved:
    """Parse ``citation``, pick the version in force on ``as_of``, attach its closure."""
    as_of = as_of or datetime.now(UTC)
    from_address = None
    if from_urn is not None:
        citing = index.by_urn(from_urn)
        if citing is None:
            return Unresolved(f"unknown citing provision {from_urn!r}")
        from_address, instrument = citing.address, instrument or citing.instrument.urn
    found = parse(citation, Context(index, instrument, from_address, as_of))
    if not isinstance(found, NodeRef):
        return found
    meta = index.version(found.instrument, found.address, as_of)
    if meta is None:  # parse only returns addresses in force on as_of
        return Unresolved(f"{citation!r} is not in force on {as_of:%Y-%m-%d}")
    return _resolved(conn, index, citation, meta, as_of)


def _resolved(
    conn: Connection, index: CitationIndex, query: str, meta: NodeMeta, as_of: datetime
) -> ResolvedCitation:
    node_id = uuid.UUID(meta.id)
    row = conn.execute(
        select(
            ProvisionNode.kind,
            ProvisionNode.status,
            ProvisionNode.text_ne,
            ProvisionNode.text_en,
            ProvisionNode.bbox,
            SourceDocument.id.label("document_id"),
            SourceDocument.sha256,
            SourceDocument.storage_uri,
            SourceDocument.original_filename,
        )
        .outerjoin(SourceDocument, SourceDocument.id == ProvisionNode.source_document_id)
        .where(ProvisionNode.id == node_id)
    ).one()
    boxes: list[list[float]] = (row.bbox or {}).get("boxes", [])
    return ResolvedCitation(
        query=query,
        as_of=as_of,
        node_id=meta.id,
        urn=meta.urn,
        instrument=meta.instrument.urn,
        kind=row.kind,
        status=row.status,
        in_force_from=meta.valid_from,
        in_force_to=meta.valid_to,
        citation={
            lang: {style: format(meta, lang, style) for style in ("short", "full", "pinpoint")}
            for lang in ("ne", "en")
        },
        text=row.text_ne or row.text_en,
        anchor=SourceAnchor(
            document_id=str(row.document_id) if row.document_id else None,
            sha256=row.sha256,
            storage_uri=row.storage_uri,
            filename=row.original_filename,
            page=meta.page,
            boxes=boxes,
        ),
        closure=_closure(conn, index, meta, as_of),
        snapshot_id=str(index.snapshot) if index.snapshot else None,
    )


def _closure(
    conn: Connection, index: CitationIndex, meta: NodeMeta, as_of: datetime
) -> dict[str, list[ClosureNode]]:
    """The snapshot's closure of ``meta``, in force on ``as_of``, by relation.

    A reachable provision is a proviso, exception, penalty, ... of this one when
    a typed edge joins it to this provision or one of its ancestors (a proviso
    to a section qualifies each of its clauses). Other reachable provisions are
    ``references`` (cited, directly or through a chain) or ``context``
    (ancestors and siblings reached through ``parent``).
    """
    out: dict[str, list[ClosureNode]] = {c: [] for c in CATEGORIES}
    if index.snapshot is None:
        return out
    node_id = uuid.UUID(meta.id)
    reachable = {
        r.reachable_id: r.depth
        for r in conn.execute(
            select(NodeClosure.reachable_id, NodeClosure.depth).where(
                NodeClosure.snapshot_id == index.snapshot, NodeClosure.node_id == node_id
            )
        )
    }
    lineage = {uuid.UUID(m.id) for m in index.lineage(meta, as_of)} | {node_id}
    typed: dict[uuid.UUID, str] = {}
    referenced: set[uuid.UUID] = set()
    for edge in conn.execute(
        select(NodeEdge.from_node, NodeEdge.to_node, NodeEdge.edge_type).where(
            or_(
                and_(NodeEdge.from_node.in_(lineage), NodeEdge.to_node.in_(reachable)),
                and_(NodeEdge.to_node.in_(lineage), NodeEdge.from_node.in_(reachable)),
            )
        )
    ):
        other = edge.to_node if edge.from_node in lineage else edge.from_node
        if edge.edge_type in CATEGORY_OF_EDGE:
            typed.setdefault(other, CATEGORY_OF_EDGE[edge.edge_type])
        elif edge.edge_type == "refers_to":
            referenced.add(other)
    for other, depth in sorted(reachable.items(), key=lambda kv: (kv[1], str(kv[0]))):
        found = index.by_id(str(other))
        if found is None or not found.in_force(as_of):
            continue
        category = typed.get(other) or ("references" if other in referenced else "context")
        out[category].append(
            ClosureNode(
                id=found.id,
                urn=found.urn,
                kind=found.steps[-1].kind if found.steps else "",
                citation=format(found, "ne", "full"),
                depth=depth,
                page=found.page,
            )
        )
    return out


def to_json(result: ResolvedCitation) -> dict[str, Any]:
    def when(moment: datetime | None) -> str | None:
        return moment.isoformat() if moment else None

    return {
        "query": result.query,
        "as_of": result.as_of.isoformat(),
        "node": {
            "id": result.node_id,
            "urn": result.urn,
            "instrument": result.instrument,
            "kind": result.kind,
            "status": result.status,
            "in_force": {"from": when(result.in_force_from), "to": when(result.in_force_to)},
            "text": result.text,
        },
        "citation": result.citation,
        "anchor": result.anchor.__dict__,
        "closure": {k: [n.__dict__ for n in v] for k, v in result.closure.items()},
        "snapshot_id": result.snapshot_id,
    }
