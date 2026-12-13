"""A hand-rolled recursive-descent parser for the provision skeleton.

Grammar (one function per non-terminal; ``TEXT`` is any line that is not a
marker the parser accepts at that point)::

    instrument  := TEXT* (division | section | schedule)*
    division    := DIVISION TEXT* (division | section)*         -- परिच्छेद-N, भाग-N, Part, Chapter
    section     := SECTION TEXT* (subsection | clause | attachment)*
    subsection  := (N) TEXT* (clause | attachment)*              -- also (अ) (आ) ...
    clause      := (क) TEXT* (subclause | attachment)*           -- also (a) (b) ...
    subclause   := (N) TEXT* attachment*                         -- also (i) (ii) ...
    attachment  := (TAR | EXPLANATION) TEXT* clause*             -- proviso / explanation
    schedule    := SCHEDULE TEXT*

Two rules keep text where it belongs:

* **Sequence.** A marker is accepted only if its ordinal is the next one
  expected at some open level: section ``५.`` only after ``४.``, clause
  ``(ग)`` only after ``(ख)``, a first child only as ``(१)``/``(क)``/``(अ)``.
  A number that merely starts a line (a table row, a list inside a clause,
  ``१.६५ प्रतिशत``) stays text.
* **Indentation.** A proviso or explanation attaches to the preceding node at
  its own indentation: ``तर`` printed at the indentation of clause (ग)'s body
  qualifies (ग), not the subclause (२) printed deeper just above it.

The deepest open level is asked first; a level that does not accept a marker
returns to its parent. Text always belongs to the deepest open node.
"""

from dataclasses import dataclass, field

from legal_graph.lines import Line
from legal_graph.markers import Marker, classify
from legal_graph.ordinals import Ordinal, Series
from legal_graph.tree import Kind, ParsedNode

INDENT_TOLERANCE = 3.0
"""Points by which an attachment may sit left of the node it qualifies."""

_SUBSECTION_SERIES: tuple[Series, ...] = ("number", "vowel")
_CLAUSE_SERIES: tuple[Series, ...] = ("consonant", "latin")
_SUBCLAUSE_SERIES: tuple[Series, ...] = ("number", "roman")


@dataclass
class ParsedInstrument:
    root: ParsedNode
    preamble: list[Line] = field(default_factory=list)

    @property
    def nodes(self) -> list[ParsedNode]:
        return self.root.walk()[1:]


def _next(previous: Ordinal | None, candidate: Ordinal, series: tuple[Series, ...]) -> bool:
    """Is ``candidate`` the sibling expected after ``previous``?"""
    if candidate.series not in series:
        return False
    if previous is None:
        return candidate.value == 1 and candidate.suffix == 0
    if candidate.series != previous.series:
        return False
    if candidate.value == previous.value + 1 and candidate.suffix == 0:
        return True
    return candidate.value == previous.value and candidate.suffix == previous.suffix + 1


def _last(node: ParsedNode, kinds: tuple[Kind, ...]) -> Ordinal | None:
    for child in reversed(node.children):
        if child.kind in kinds:
            return child.ordinal
    return None


class Parser:
    def __init__(self, lines: list[Line]) -> None:
        self.lines = lines
        self.pos = 0
        self.last_section: Ordinal | None = None
        self.in_schedule = False

    # ---------------------------------------------------------------- tokens

    def _peek(self) -> tuple[Line, Marker | None]:
        line = self.lines[self.pos]
        previous = self.lines[self.pos - 1] if self.pos else None
        return line, classify(line, previous)

    def _take(self, node: ParsedNode) -> None:
        node.lines.append(self.lines[self.pos])
        self.pos += 1

    # ---------------------------------------------------------------- claims

    def _claim(self, node: ParsedNode, line: Line, marker: Marker) -> tuple[Kind, Ordinal] | None:
        """The child ``node`` would open for ``marker``, if it accepts it."""
        if marker.kind == "schedule" or self.in_schedule:
            # a schedule hangs off the instrument and is free text until the next one
            if node.kind == "instrument" and marker.kind == "schedule":
                return "schedule", marker.candidates[0]
            return None
        if marker.kind in ("proviso", "explanation"):
            return self._claim_attachment(node, line, marker)
        if marker.kind in ("part", "chapter"):
            return self._claim_division(node, marker)
        if marker.kind == "section":
            return self._claim_section(node, marker)
        return self._claim_bracketed(node, marker)

    def _claim_section(self, node: ParsedNode, marker: Marker) -> tuple[Kind, Ordinal] | None:
        """Sections are numbered through the whole instrument, across chapters."""
        ordinal = marker.candidates[0]
        if node.kind in ("instrument", "part", "chapter") and _next(
            self.last_section, ordinal, ("number",)
        ):
            return "section", ordinal
        return None

    @staticmethod
    def _claim_attachment(
        node: ParsedNode, line: Line, marker: Marker
    ) -> tuple[Kind, Ordinal] | None:
        if node.kind not in ("section", "subsection", "clause", "subclause"):
            return None
        if node.kind != "section" and line.x0 < node.marker_x0 - INDENT_TOLERANCE:
            return None  # printed left of this node: it qualifies an ancestor
        kind: Kind = "proviso" if marker.kind == "proviso" else "explanation"
        count = sum(1 for c in node.children if c.kind == kind)
        return kind, Ordinal(marker.candidates[0].raw, "number", count + 1)

    @staticmethod
    def _claim_division(node: ParsedNode, marker: Marker) -> tuple[Kind, Ordinal] | None:
        kind: Kind = "part" if marker.kind == "part" else "chapter"
        allowed: dict[str, tuple[Kind, ...]] = {
            "instrument": ("part", "chapter"),
            "part": ("chapter",),
        }
        if kind not in allowed.get(node.kind, ()):
            return None
        ordinal = marker.candidates[0]
        previous = _last(node, (kind,))
        if previous is None or _next(previous, ordinal, (ordinal.series,)):
            return kind, ordinal
        return None

    @staticmethod
    def _claim_bracketed(node: ParsedNode, marker: Marker) -> tuple[Kind, Ordinal] | None:
        options: list[tuple[Kind, tuple[Kind, ...], tuple[Series, ...]]] = []
        if node.kind == "section":
            options = [
                ("subsection", ("subsection", "clause"), _SUBSECTION_SERIES),
                ("clause", ("subsection", "clause"), _CLAUSE_SERIES),
            ]
        elif node.kind in ("subsection", "proviso", "explanation"):
            options = [("clause", ("clause",), _CLAUSE_SERIES)]
        elif (
            node.kind == "clause"
            and node.parent is not None
            and node.parent.kind in ("section", "subsection")
        ):
            options = [("subclause", ("subclause",), _SUBCLAUSE_SERIES)]
        for ordinal in marker.candidates:
            for child_kind, siblings, series in options:
                if _next(_last(node, siblings), ordinal, series):
                    return child_kind, ordinal
        return None

    def _claimed_above(self, stack: list[ParsedNode], line: Line, marker: Marker) -> bool:
        return any(self._claim(n, line, marker) is not None for n in stack)

    # ---------------------------------------------------------------- grammar

    def parse(self) -> ParsedInstrument:
        root = ParsedNode("instrument", None)
        result = ParsedInstrument(root)
        while self.pos < len(self.lines):
            line, marker = self._peek()
            claim = self._claim(root, line, marker) if marker else None
            if claim is None:
                target = self._deepest(root)
                if target is root:
                    result.preamble.append(line)
                    self.pos += 1
                else:
                    self._take(target)
                continue
            self._open(root, [], claim)
        return result

    @staticmethod
    def _deepest(node: ParsedNode) -> ParsedNode:
        while node.children:
            node = node.children[-1]
        return node

    def _open(
        self, parent: ParsedNode, stack: list[ParsedNode], claim: tuple[Kind, Ordinal]
    ) -> None:
        kind, ordinal = claim
        child = parent.add(ParsedNode(kind, ordinal))
        if kind == "section":
            self.last_section = ordinal
        if kind == "schedule":
            self.in_schedule = True
        self._take(child)  # the marker line
        self._body(child, [parent, *stack])

    def _body(self, node: ParsedNode, ancestors: list[ParsedNode]) -> None:
        """Consume text and accepted children until a marker an ancestor owns."""
        while self.pos < len(self.lines):
            line, marker = self._peek()
            if marker is None:
                self._take(node)
                continue
            claim = self._claim(node, line, marker)
            if claim is not None:
                self._open(node, ancestors, claim)
                continue
            if self._claimed_above(ancestors, line, marker):
                return
            self._take(node)  # a marker nobody expects: running text


def parse_lines(lines: list[Line]) -> ParsedInstrument:
    return Parser(lines).parse()
