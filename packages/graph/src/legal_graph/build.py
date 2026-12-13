"""From normalised pages to an instrument graph: nodes, edges, references.

``build_instrument`` is pure (no database). Its result serialises to the
golden-file JSON and is what ``store`` writes.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from legal_ingest.models import BBox, NormalisedPage

from legal_graph.lines import Line, boxed, page_index
from legal_graph.markers import split_inline
from legal_graph.ordinals import Ordinal
from legal_graph.parser import ParsedInstrument, parse_lines
from legal_graph.profiles import Profile
from legal_graph.references import Resolution, find_references, resolve
from legal_graph.relations import Citation, find_relations
from legal_graph.tree import ParsedNode

EdgeType = Literal[
    "parent",
    "refers_to",
    "defines",
    "proviso_of",
    "exception_to",
    "explanation_of",
    "penalty_for",
    "schedule_of",
]
"""Node-to-node edges. Every edge reads "from <type> to": a child's ``parent``
is its parent; a proviso is ``proviso_of`` the node it qualifies."""

NODE_URN_SEPARATOR = "#"
DEFERRAL_PHRASES = ("तोकिए बमोजिम", "तोकिएको", "तोकिएका", "as prescribed", "as may be prescribed")
PENALTY_PHRASES = (
    "सजाय हुनेछ",
    "जरिवाना हुनेछ",
    "कैद हुनेछ",
    "सजाय गरिनेछ",
    "shall be punished",
    "shall be liable to a fine",
    "punishable with",
)
_QUOTES = "“\"‘'"


@dataclass(frozen=True)
class InstrumentMeta:
    urn: str
    """Work URN of the instrument, without a version; must not contain ``@`` or ``#``."""
    profile: Profile
    instrument_type: str
    version: str
    title_ne: str | None = None
    title_en: str | None = None
    year_bs: int | None = None
    number: int | None = None
    language: Literal["ne", "en"] = "ne"
    citation_title_ne: str | None = None
    """How the instrument is cited; defaults to ``title_ne``."""
    citation_title_en: str | None = None


@dataclass(frozen=True)
class NodeRecord:
    path: str
    urn: str
    parent: str | None
    kind: str
    ordinal: str
    ordinal_normalised: int
    ordinal_suffix: int
    citation_label_ne: str
    citation_label_en: str
    text: str
    page: int
    bbox: list[dict[str, float]]
    """One box per page the node's text is on: ``{page, x0, top, x1, bottom}``."""
    text_sha256: str
    deferred_to_rules: bool


@dataclass(frozen=True)
class EdgeRecord:
    from_path: str
    to_path: str
    edge_type: EdgeType
    note: str | None = None


@dataclass(frozen=True)
class ReferenceRecord:
    from_path: str
    surface: str
    status: str
    target_path: str | None
    target_instrument: dict[str, Any] | None
    effect: str | None
    detail: str


@dataclass(frozen=True)
class RelationRecord:
    edge_type: str
    source_path: str
    citation: dict[str, Any]


@dataclass(frozen=True)
class ExceptionRecord:
    kind: str
    node_path: str | None
    surface: str
    detail: str


@dataclass
class InstrumentGraph:
    meta: InstrumentMeta
    preamble: str
    nodes: list[NodeRecord] = field(default_factory=list)
    edges: list[EdgeRecord] = field(default_factory=list)
    references: list[ReferenceRecord] = field(default_factory=list)
    relations: list[RelationRecord] = field(default_factory=list)
    exceptions: list[ExceptionRecord] = field(default_factory=list)
    parsed: ParsedInstrument | None = None
    source: list[Line] = field(default_factory=list)
    """The lines the parser was given (after inline splits)."""

    def uncovered(self) -> list[Line]:
        """Source lines that are in neither the preamble nor exactly one node."""
        if self.parsed is None:
            return list(self.source)
        placed = [*self.parsed.preamble, *(ln for n in self.parsed.nodes for ln in n.lines)]
        counts: dict[tuple[int, int], int] = {}
        for line in placed:
            counts[(line.page, line.start)] = counts.get((line.page, line.start), 0) + 1
        return [ln for ln in self.source if counts.get((ln.page, ln.start)) != 1]

    def node(self, path: str) -> NodeRecord:
        return next(n for n in self.nodes if n.path == path)

    def to_json(self) -> dict[str, Any]:
        """The golden-file form: everything the parser decided, nothing derived later."""
        return {
            "instrument": {
                "urn": self.meta.urn,
                "type": self.meta.instrument_type,
                "version": self.meta.version,
                "title_ne": self.meta.title_ne,
                "number": self.meta.number,
                "year_bs": self.meta.year_bs,
                "preamble": self.preamble,
            },
            "nodes": [_jsonable(n) for n in self.nodes],
            "edges": [_jsonable(e) for e in self.edges],
            "references": [_jsonable(r) for r in self.references],
            "relations": [_jsonable(r) for r in self.relations],
            "exceptions": [_jsonable(e) for e in self.exceptions],
        }


def _jsonable(record: object) -> dict[str, Any]:
    return dict(vars(record))


# ------------------------------------------------------------------ labels


def _chain(node: ParsedNode) -> list[ParsedNode]:
    return [n for n in reversed([node, *node.ancestors()]) if n.kind != "instrument"]


def citation_labels(node: ParsedNode, profile: Profile) -> tuple[str, str]:
    """``दफा ४(१)(क)`` / ``Section 4(1)(a)``; directives use बुँदा / Point."""
    if node.kind in ("part", "chapter", "schedule"):
        return _heading_label(node, profile)
    if node.kind in ("proviso", "explanation"):
        return _attachment_label(node, profile)
    return _provision_label(node, profile)


def _heading_label(node: ParsedNode, profile: Profile) -> tuple[str, str]:
    ne_word, en_word = profile.words_ne[node.kind], profile.words_en[node.kind]
    if not node.number.raw:  # an unnumbered schedule
        return ne_word, en_word
    return f"{ne_word}-{node.number.raw}", f"{en_word} {node.number.latin()}"


def _attachment_label(node: ParsedNode, profile: Profile) -> tuple[str, str]:
    if node.parent is None:
        raise ValueError(f"a {node.kind} must attach to a provision")
    ne, en = citation_labels(node.parent, profile)
    nth = node.number.value
    ne_word, en_word = (
        ("प्रतिबन्धात्मक वाक्यांश", "proviso") if node.kind == "proviso" else ("स्पष्टीकरण", "explanation")
    )
    if nth > 1:
        return f"{ne} को {ne_word} ({_deva(nth)})", f"{en}, {en_word} {nth}"
    return f"{ne} को {ne_word}", f"{en}, {en_word}"


def _provision_label(node: ParsedNode, profile: Profile) -> tuple[str, str]:
    """Sections and what hangs under them: anchored on the nearest section or attachment."""
    chain = _chain(node)
    anchor_index = max(
        (i for i, n in enumerate(chain) if n.kind in ("proviso", "explanation", "section")),
        default=None,
    )
    anchor = chain[anchor_index] if anchor_index is not None else None
    rest = chain[anchor_index + 1 :] if anchor_index is not None else chain
    tail_ne = "".join(f"({n.number.raw})" for n in rest)
    tail_en = "".join(f"({n.number.latin()})" for n in rest)
    if anchor is None:
        return tail_ne, tail_en
    if anchor.kind == "section":
        return (
            f"{profile.words_ne['section']} {anchor.number.raw}{tail_ne}",
            f"{profile.words_en['section']} {anchor.number.latin()}{tail_en}",
        )
    ne, en = citation_labels(anchor, profile)
    return f"{ne} {tail_ne}", f"{en} {tail_en}"


def _deva(n: int) -> str:
    return "".join("०१२३४५६७८९"[int(d)] for d in str(n))


# ------------------------------------------------------------------ nodes


def deferred_to_rules(text: str) -> bool:
    """Does the text displace its operative content to subordinate legislation?

    A text that quotes the phrase (``“तोकिएको” भन्नाले ...``) is defining the
    word, not deferring to rules, and is not flagged.
    """
    lowered = text.lower()
    found = False
    for phrase in DEFERRAL_PHRASES:
        i = lowered.find(phrase.lower())
        while i >= 0:
            if i and lowered[i - 1] in _QUOTES:
                return False
            found = True
            i = lowered.find(phrase.lower(), i + 1)
    return found


def _boxes(lines: list[Line]) -> list[dict[str, float]]:
    by_page: dict[int, list[BBox]] = {}
    for line in lines:
        by_page.setdefault(line.page, []).append(line.box)
    return [
        {"page": page, **{k: round(v, 1) for k, v in BBox.union(boxes).model_dump().items()}}
        for page, boxes in by_page.items()
    ]


def _record(node: ParsedNode, meta: InstrumentMeta) -> NodeRecord:
    if not node.lines:
        raise ValueError(f"{node.kind} {node.number.raw} has no text")
    path = node.path()
    parent = node.parent.path() if node.parent and node.parent.kind != "instrument" else None
    ne, en = citation_labels(node, meta.profile)
    text = node.text
    return NodeRecord(
        path=path,
        urn=f"{meta.urn}{NODE_URN_SEPARATOR}{path}@{meta.version}",
        parent=parent,
        kind=node.kind,
        ordinal=node.number.raw,
        ordinal_normalised=node.number.value,
        ordinal_suffix=node.number.suffix,
        citation_label_ne=ne,
        citation_label_en=en,
        text=text,
        page=node.lines[0].page,
        bbox=_boxes(node.lines),
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        deferred_to_rules=deferred_to_rules(text),
    )


# ------------------------------------------------------------------ build


def build_instrument(
    lines: Sequence[Line], meta: InstrumentMeta, pages: Sequence[NormalisedPage]
) -> InstrumentGraph:
    by_page = page_index(pages)
    prepared = [boxed(line, by_page) for line in split_inline(list(lines))]
    parsed = parse_lines(prepared)
    graph = InstrumentGraph(
        meta=meta,
        preamble=" ".join(line.text for line in parsed.preamble),
        parsed=parsed,
        source=prepared,
    )
    nodes = parsed.nodes
    graph.nodes = [_record(n, meta) for n in nodes]
    for node in nodes:
        path = node.path()
        if node.parent is not None and node.parent.kind != "instrument":
            graph.edges.append(EdgeRecord(path, node.parent.path(), "parent"))
            if node.kind == "proviso":
                graph.edges.append(EdgeRecord(path, node.parent.path(), "proviso_of"))
            elif node.kind == "explanation":
                graph.edges.append(EdgeRecord(path, node.parent.path(), "explanation_of"))
    _add_references(graph, parsed, meta.profile)
    _add_relations(graph, nodes, meta.profile)
    return graph


def _add_references(graph: InstrumentGraph, parsed: ParsedInstrument, profile: Profile) -> None:
    for node in parsed.nodes:
        path = node.path()
        penalty = any(p.lower() in node.text.lower() for p in PENALTY_PHRASES)
        for ref in find_references(node.text, profile):
            resolution = resolve(ref, node, parsed.root)
            graph.references.append(_reference_record(path, resolution))
            if resolution.status == "unresolved":
                graph.exceptions.append(
                    ExceptionRecord("unresolved_reference", path, ref.surface, resolution.detail)
                )
            elif resolution.status == "external":
                graph.exceptions.append(
                    ExceptionRecord("external_reference", path, ref.surface, resolution.detail)
                )
            target = resolution.target
            if target is None or target is node:
                continue
            to = target.path()
            _edge(graph, EdgeRecord(path, to, "refers_to"))
            if ref.effect == "notwithstanding":
                _edge(graph, EdgeRecord(path, to, "exception_to", "notwithstanding"))
            elif ref.effect == "except":
                _edge(graph, EdgeRecord(to, path, "exception_to", "except"))
            if target.kind == "schedule":
                _edge(graph, EdgeRecord(to, path, "schedule_of"))
            elif penalty:
                _edge(graph, EdgeRecord(path, to, "penalty_for"))


def _edge(graph: InstrumentGraph, edge: EdgeRecord) -> None:
    if not any(
        (e.from_path, e.to_path, e.edge_type) == (edge.from_path, edge.to_path, edge.edge_type)
        for e in graph.edges
    ):
        graph.edges.append(edge)


def _reference_record(path: str, resolution: Resolution) -> ReferenceRecord:
    ref = resolution.reference
    instrument = None
    if resolution.status == "cross_instrument":
        head = ref.chain[0]
        instrument = {
            "number": head.ordinal.value,
            "year": head.year.raw if head.year else None,
            "steps": [[s.level, s.ordinal.raw] for s in resolution.remaining],
        }
    return ReferenceRecord(
        from_path=path,
        surface=ref.surface,
        status=resolution.status,
        target_path=resolution.target.path() if resolution.target is not None else None,
        target_instrument=instrument,
        effect=ref.effect,
        detail=resolution.detail,
    )


def _citation_json(citation: Citation) -> dict[str, Any]:
    return {
        "kind": citation.kind,
        "surface": citation.surface,
        "number": citation.number,
        "year": citation.year,
        "title": citation.title,
    }


def _add_relations(graph: InstrumentGraph, nodes: list[ParsedNode], profile: Profile) -> None:
    relations, unidentified = find_relations(nodes, profile)
    graph.relations = [
        RelationRecord(r.edge_type, r.source.path(), _citation_json(r.citation)) for r in relations
    ]
    graph.exceptions.extend(
        ExceptionRecord(
            "unresolved_instrument",
            u.source.path(),
            u.surface,
            "repealed instruments named only as a class (e.g. later circulars); not identified",
        )
        for u in unidentified
    )


__all__ = [
    "EdgeRecord",
    "InstrumentGraph",
    "InstrumentMeta",
    "NodeRecord",
    "Ordinal",
    "build_instrument",
    "citation_labels",
    "deferred_to_rules",
]
