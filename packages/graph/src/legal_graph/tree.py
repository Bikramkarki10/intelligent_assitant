"""The parsed provision tree, before it is given URNs and stored."""

from dataclasses import dataclass, field
from typing import Literal

from legal_graph.lines import Line
from legal_graph.ordinals import Ordinal

Kind = Literal[
    "instrument",
    "part",
    "chapter",
    "section",
    "subsection",
    "clause",
    "subclause",
    "proviso",
    "explanation",
    "schedule",
]

PATH_PREFIX: dict[str, str] = {
    "part": "pt",
    "chapter": "ch",
    "section": "s",
    "subsection": "ss",
    "clause": "cl",
    "subclause": "sc",
    "proviso": "pv",
    "explanation": "ex",
    "schedule": "sch",
}


@dataclass(eq=False)
class ParsedNode:
    kind: Kind
    ordinal: Ordinal | None
    lines: list[Line] = field(default_factory=list)
    children: list["ParsedNode"] = field(default_factory=list)
    parent: "ParsedNode | None" = None

    @property
    def marker_x0(self) -> float:
        return self.lines[0].x0 if self.lines else 0.0

    @property
    def text(self) -> str:
        """The node's own text (children excluded), printed lines joined by spaces."""
        return " ".join(line.text for line in self.lines)

    def add(self, child: "ParsedNode") -> "ParsedNode":
        child.parent = self
        self.children.append(child)
        return child

    def ancestors(self) -> list["ParsedNode"]:
        out: list[ParsedNode] = []
        node = self.parent
        while node is not None:
            out.append(node)
            node = node.parent
        return out

    def walk(self) -> list["ParsedNode"]:
        """This node and every descendant, in document order."""
        out: list[ParsedNode] = [self]
        for child in self.children:
            out.extend(child.walk())
        return out

    @property
    def number(self) -> Ordinal:
        """The ordinal of a provision; only the instrument root has none."""
        if self.ordinal is None:
            raise ValueError(f"a {self.kind} node has no ordinal")
        return self.ordinal

    def path_label(self) -> str:
        label = f"{PATH_PREFIX[self.kind]}{self.number.value}"
        return label + (f"_{self.number.suffix}" if self.number.suffix else "")

    def path(self) -> str:
        """The ltree path within the instrument, e.g. ``s4.cl3.sc1``."""
        chain = [self, *self.ancestors()]
        return ".".join(n.path_label() for n in reversed(chain) if n.kind != "instrument")
