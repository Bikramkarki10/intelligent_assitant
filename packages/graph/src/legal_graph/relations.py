"""Instrument-level relations from repeal, savings and amendment provisions.

* A **repeal** provision (``... खारेज गरिएको छ``, ``is hereby repealed``)
  yields ``repeals`` from this instrument to each instrument it cites.
* A **savings** provision (``... बमोजिम भए गरेका काम कारवाही यसै ...
  बमोजिम भए गरेको मानिनेछ``, ``anything done ... shall be deemed``) yields
  ``saved_by`` from each repealed instrument to this one. The repealed
  instrument's status becomes ``saved``, not ``repealed``; nothing is deleted.
* An **amendment** provision (``संशोधन गरिएको छ``, ``is amended``) yields
  ``amends``.

A cited instrument that cannot be identified (``सो पश्चात् जारी भएका ...
परिपत्रहरु``, "circulars issued after that") is recorded as an exception.
"""

from dataclasses import dataclass
from typing import Literal

from legal_graph.ordinals import DEVANAGARI_DIGITS, digit_value
from legal_graph.profiles import Profile
from legal_graph.references import find_references, resolve, year_of
from legal_graph.tree import ParsedNode

RelationType = Literal["repeals", "amends", "saved_by"]

REPEAL_VERBS = (
    "खारेज गरिएको छ",
    "खारेज गरिएका छन्",
    "खारेज गरिएकोछ",
    "खारेज गरेको छ",
    "is hereby repealed",
    "are hereby repealed",
    "is repealed",
    "are repealed",
)
AMEND_VERBS = ("संशोधन गरिएको छ", "संशोधन गरिएका छन्", "is hereby amended", "is amended")
SAVINGS_ACTS = (
    "भए गरेका काम कारवाही",
    "भए गरेका काम कारबाही",
    "भएका काम कारबाही",
    "भएका काम कारवाही",
    "anything done",
    "action taken",
)
SAVINGS_EFFECTS = ("मानिनेछ", "मानिने छ", "deemed", "shall not affect", "saved")
UNIDENTIFIED = ("परिपत्र", "circular")
_TITLE_STOPS = frozenset({"यस", "यो", "र", "तथा", "को", "।", "the", "The"})


@dataclass(frozen=True)
class Citation:
    kind: Literal["directive", "act"]
    surface: str
    number: int | None = None
    year: int | None = None
    title: str | None = None

    def key(self) -> str:
        if self.kind == "directive":
            return f"directive:{self.year}:{self.number}"
        return f"act:{self.year}:{self.title}"


@dataclass(frozen=True)
class Relation:
    edge_type: RelationType
    citation: Citation
    source: ParsedNode
    """The repeal / savings / amendment provision this relation comes from."""


@dataclass(frozen=True)
class Unidentified:
    source: ParsedNode
    surface: str


def _text_with_children(node: ParsedNode) -> str:
    return " ".join(n.text for n in node.walk())


def _has(text: str, phrases: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(p.lower() in lowered for p in phrases)


def is_savings(node: ParsedNode) -> bool:
    return _has(node.text, SAVINGS_ACTS) and _has(node.text, SAVINGS_EFFECTS)


def citations(text: str, profile: Profile) -> list[Citation]:
    out: list[Citation] = []
    for ref in find_references(text, profile):
        head = ref.chain[0]
        if head.level == "instrument" and len(ref.chain) == 1 and head.year is not None:
            out.append(Citation("directive", ref.surface, head.ordinal.value, year_of(head.year)))
    out.extend(_act_citations(text))
    return out


def _act_citations(text: str) -> list[Citation]:
    """``<title> ऐन, २०५८`` / ``<Title> Act, 2058``."""
    out: list[Citation] = []
    for word in ("ऐन,", "Act,"):
        i = text.find(word)
        while i >= 0:
            j = i + len(word)
            while j < len(text) and text[j] == " ":
                j += 1
            k = j
            while k < len(text) and (text[k].isdigit() or text[k] in DEVANAGARI_DIGITS):
                k += 1
            year = digit_value(text[j:k]) if k > j else None
            if year is not None and k - j == 4:
                words = text[:i].split()
                title: list[str] = []
                for w in reversed(words[-6:]):
                    if (
                        w in _TITLE_STOPS
                        or w.endswith(("।", ",", ")", ":", "ः"))
                        or w.startswith("(")
                    ):
                        break
                    title.insert(0, w)
                name = " ".join([*title, word.rstrip(",")])
                out.append(Citation("act", f"{name}, {text[j:k]}", year=year, title=name))
            i = text.find(word, i + 1)
    return out


def find_relations(
    nodes: list[ParsedNode], profile: Profile
) -> tuple[list[Relation], list[Unidentified]]:
    relations: list[Relation] = []
    unidentified: list[Unidentified] = []
    repealed: list[Relation] = []
    for node in nodes:
        own = node.text
        if _has(own, REPEAL_VERBS):
            scope = _text_with_children(node)
            for citation in citations(scope, profile):
                relation = Relation("repeals", citation, node)
                relations.append(relation)
                repealed.append(relation)
            if _has(scope, UNIDENTIFIED):
                start = next(scope.lower().find(w) for w in UNIDENTIFIED if w in scope.lower())
                unidentified.append(Unidentified(node, scope[max(0, start - 80) : start + 20]))
        elif _has(own, AMEND_VERBS):
            relations.extend(Relation("amends", c, node) for c in citations(own, profile))
    savings = [n for n in nodes if is_savings(n)]
    for node in savings:
        # a savings clause usually points at the repeal clause it saves ("उपबुँदा (१)
        # बमोजिम खारेज गरिएका ..."); with no such pointer it saves every repeal here.
        targets = [r for r in repealed if _cites_node(node, r.source, profile)] or repealed
        relations.extend(Relation("saved_by", r.citation, node) for r in targets)
    return relations, unidentified


def _cites_node(node: ParsedNode, target: ParsedNode, profile: Profile) -> bool:
    root = node
    while root.parent is not None:
        root = root.parent
    return any(
        resolve(ref, node, root).target is target for ref in find_references(node.text, profile)
    )
