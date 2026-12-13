"""Cross-references in provision text, parsed and resolved against the tree.

Reference grammar (recursive descent over characters)::

    reference := head [ "को" step ]*
    head      := INSTRUMENT | level
    step      := level
    level     := WORD ["नं" ["."]] group ( SEP group )*     -- दफा ३, ४ र ५
               | WORD ["नं" ["."]] group "देखि" group "सम्म"  -- a range
    group     := ORD ( "(" ORD ")" )*  |  ( "(" ORD ")" )+    -- ३२(१)(ग) | (१)(ग)
    INSTRUMENT:= "निर्देशन" "नं" ["."] ORD ["/" ORD]          -- another directive

``WORD`` is what the instrument calls a level (दफा, उपदफा, खण्ड, बुँदा,
उपबुँदा, परिच्छेद, अनुसूची, section, ...); see ``profiles``. A word glued
to other letters (``खण्डमा``, "in the event") is not a reference.

Resolution: a chain that starts with a section (or chapter, schedule) is
absolute within the instrument; one that starts lower (``उपदफा (२) को खण्ड
(ग)``) is relative and resolves from the referring node outwards, nearest
enclosing provision first. A reference that names another Act is external;
one that names another directive is resolved across instruments later. Every
reference is kept with its outcome; none is dropped.
"""

from dataclasses import dataclass, field
from typing import Literal

from legal_graph.ordinals import DEVANAGARI_DIGITS, Ordinal, digit_value, parse_ordinal
from legal_graph.profiles import Profile
from legal_graph.tree import ParsedNode

Level = Literal[
    "instrument", "part", "chapter", "section", "subsection", "clause", "subclause", "schedule"
]
Status = Literal["resolved", "cross_instrument", "external", "unresolved"]
Effect = Literal["notwithstanding", "except"]

_SEPARATORS = (",", " र ", " वा ", " तथा ", " and ", " or ", "/")
_NOTWITHSTANDING_AFTER = (
    "मा जुनसुकै कुरा लेखिएको भए तापनि",
    "मा जुनसुकै कुरा लेखिएको भएतापनि",
    "मा जे सुकै लेखिएको भए तापनि",
    "मा अन्यत्र जुनसुकै",
)
_EXCEPT_AFTER = ("बाहेक", "को अवस्थामा बाहेक", "मा उल्लेख भएको अवस्थामा बाहेक", "मा लेखिए बाहेक")
_NOTWITHSTANDING_BEFORE = ("notwithstanding anything contained in", "notwithstanding anything in")
_EXCEPT_BEFORE = ("except as provided in", "except in the case of")
_EXTERNAL_WORDS = ("ऐन", "नियमावली", "नियम,", "Act", "Rules", "Regulations")
_SELF_WORDS = ("यस", "यो", "यसै", "this", "This")
_PARENT_LEVEL: dict[str, tuple[Level, ...]] = {
    "subsection": ("section",),
    "clause": ("subsection", "section"),
    "subclause": ("clause",),
}


@dataclass(frozen=True)
class Step:
    level: Level
    ordinal: Ordinal
    year: Ordinal | None = None
    """For an instrument step ``निर्देशन नं. १/०७९``: the ``०७९``."""


@dataclass(frozen=True)
class Reference:
    start: int
    end: int
    surface: str
    chain: tuple[Step, ...]
    external: str | None = None
    """The words naming another instrument (``नेपाल राष्ट्र बैंक ऐन, २०५८ को``)."""
    effect: Effect | None = None


@dataclass
class Resolution:
    reference: Reference
    status: Status
    target: ParsedNode | None = None
    detail: str = ""
    remaining: tuple[Step, ...] = field(default_factory=tuple)
    """For a cross-instrument reference: the steps inside the other instrument."""


# ------------------------------------------------------------------ scanning


class _Scanner:
    def __init__(self, text: str, profile: Profile) -> None:
        self.text = text
        self.words = sorted(profile.reference_words, key=len, reverse=True)
        self.levels = profile.reference_words

    def _space(self, i: int) -> int:
        while i < len(self.text) and self.text[i] in " ‌‍":
            i += 1
        return i

    def _boundary_before(self, i: int) -> bool:
        if i == 0:
            return True
        prev = self.text[i - 1]
        return not (prev.isalnum() or "ऀ" <= prev <= "ॿ")

    def _keyword(self, i: int) -> tuple[str, int] | None:
        if not self._boundary_before(i):
            return None
        lowered = self.text[i : i + 16].lower()
        for word in self.words:
            if lowered.startswith(word.lower()):
                end = i + len(word)
                nxt = self.text[end : end + 1]
                if nxt and (nxt.isspace() or nxt in "(.-–" or _digit(nxt)):
                    return self.levels[word], end
        return None

    def _number_label(self, i: int) -> int:
        """Skip a joining dash (``अनुसूची-१``) and an optional ``नं.`` / ``No.``."""
        j = self._space(i)
        while j < len(self.text) and self.text[j] in "-–":
            j = self._space(j + 1)
        for label in ("नं.", "नं", "न.", "No.", "no."):
            if self.text.startswith(label, j):
                return self._space(j + len(label))
        return j

    def _bare_ordinal(self, i: int) -> tuple[Ordinal, int] | None:
        j = i
        while j < len(self.text) and _digit(self.text[j]):
            j += 1
        if j == i:
            return None
        # one inserted letter glued to the number (६ख) unless it starts a word (६को)
        if j < len(self.text) and "क" <= self.text[j] <= "ह":
            after = self.text[j + 1 : j + 2]
            if not after or not ("ऀ" <= after <= "ॿ"):
                j += 1
        ordinal = parse_ordinal(self.text[i:j])
        return (ordinal, j) if ordinal else None

    def _paren_ordinal(self, i: int) -> tuple[Ordinal, int] | None:
        if not self.text.startswith("(", i):
            return None
        close = self.text.find(")", i + 1, i + 8)
        if close < 0:
            return None
        ordinal = parse_ordinal(self.text[i + 1 : close].strip())
        return (ordinal, close + 1) if ordinal else None

    def group(self, i: int, level: Level) -> tuple[list[Step], int] | None:
        """``३२(१)(ग)`` or ``(१)(ग)``: a head ordinal and glued bracketed ordinals."""
        steps: list[Step] = []
        first = self._bare_ordinal(i) or self._paren_ordinal(i)
        if first is None:
            return None
        steps.append(Step(level, first[0]))
        j = first[1]
        while (k := self._space(j)) < len(self.text) and (nxt := self._paren_ordinal(k)):
            child = _child_level(steps[-1].level, nxt[0])
            if child is None:
                break
            steps.append(Step(child, nxt[0]))
            j = nxt[1]
        return steps, j

    def level(self, i: int) -> tuple[list[list[Step]], int] | None:
        """A level word with one or more ordinal groups (a list or a range)."""
        found = self._keyword(i)
        if found is None:
            return None
        level, j = found
        j = self._number_label(j)
        first = self.group(j, level)  # type: ignore[arg-type]
        if first is None:
            return None
        groups = [first[0]]
        j = first[1]
        # a range: दफा ३ देखि ५ सम्म
        k = self._space(j)
        if self.text.startswith("देखि", k):
            end = self.group(self._space(k + len("देखि")), level)  # type: ignore[arg-type]
            if end is not None and len(groups[0]) == 1 and len(end[0]) == 1:
                lo, hi = groups[0][0].ordinal, end[0][0].ordinal
                if lo.series == hi.series == "number" and 0 < hi.value - lo.value <= 50:
                    groups = [
                        [Step(level, Ordinal(_like(lo, v), "number", v))]  # type: ignore[arg-type]
                        for v in range(lo.value, hi.value + 1)
                    ]
                    j = end[1]
                    k = self._space(j)
                    if self.text.startswith("सम्म", k):
                        j = k + len("सम्म")
                    return groups, j
        # a list: दफा ३, ४ र ५ / खण्ड (क) वा (ख)
        while True:
            matched = False
            for sep in _SEPARATORS:
                if self.text.startswith(sep, j) or self.text.startswith(sep.lstrip(), j):
                    k = self._space(
                        j + (len(sep) if self.text.startswith(sep, j) else len(sep.lstrip()))
                    )
                    more = self.group(k, level)  # type: ignore[arg-type]
                    if more is not None:
                        groups.append(more[0])
                        j = more[1]
                        matched = True
                        break
            if not matched:
                return groups, j

    def instrument(self, i: int) -> tuple[Step, int] | None:
        if not self._boundary_before(i) or not self.text.startswith("निर्देशन", i):
            return None
        j = self._space(i + len("निर्देशन"))
        if not (self.text.startswith("नं", j)):
            return None
        j = self._number_label(j)
        number = self._bare_ordinal(j)
        if number is None:
            return None
        ordinal, j = number
        year = None
        k = self._space(j)
        if self.text.startswith("/", k):
            found = self._bare_ordinal(self._space(k + 1))
            if found is not None:
                year, j = found
        return Step("instrument", ordinal, year), j

    def connector(self, j: int) -> int | None:
        """``को`` (glued or spaced) / ``of`` linking to a lower level."""
        for glue in ("को ", " को ", "का ", " का ", " of "):
            if self.text.startswith(glue, j):
                return self._space(j + len(glue))
        return None


def _digit(ch: str) -> bool:
    return "0" <= ch <= "9" or ch in DEVANAGARI_DIGITS


def _like(sample: Ordinal, value: int) -> str:
    if sample.raw and sample.raw[0] in DEVANAGARI_DIGITS:
        return "".join(DEVANAGARI_DIGITS[int(d)] for d in str(value))
    return str(value)


def _child_level(parent: Level, ordinal: Ordinal) -> Level | None:
    if parent == "section":
        return "subsection" if ordinal.series in ("number", "vowel") else "clause"
    if parent == "subsection":
        return "clause" if ordinal.series in ("consonant", "latin") else None
    if parent == "clause":
        return "subclause" if ordinal.series in ("number", "roman") else None
    return None


def find_references(text: str, profile: Profile) -> list[Reference]:
    scanner = _Scanner(text, profile)
    out: list[Reference] = []
    i = 0
    while i < len(text):
        parsed = _reference_at(scanner, i)
        if parsed is None:
            i += 1
            continue
        chains, end = parsed
        surface = text[i:end].rstrip(" ,")
        external = _external_qualifier(text[:i])
        effect = _effect(text[:i], text[end:])
        out.extend(Reference(i, end, surface, tuple(chain), external, effect) for chain in chains)
        i = end
    return out


def _reference_at(scanner: _Scanner, i: int) -> tuple[list[list[Step]], int] | None:
    prefix: list[Step] = []
    j = i
    if (instrument := scanner.instrument(i)) is not None:
        prefix, j = [instrument[0]], instrument[1]
        nxt = scanner.connector(j)
        if nxt is None or (level := scanner.level(nxt)) is None:
            return [prefix], j
        groups, j = level
    else:
        level = scanner.level(i)
        if level is None:
            return None
        groups, j = level
    # further steps: ... को उपदफा (१) को खण्ड (ग)
    while len(groups) == 1:
        nxt = scanner.connector(j)
        if nxt is None:
            break
        deeper = scanner.level(nxt)
        if deeper is None:
            break
        lower, k = deeper
        groups = [groups[0] + g for g in lower]
        j = k
    return [prefix + g for g in groups], j


def _external_qualifier(before: str) -> str | None:
    """The words naming another Act or Rules just before a reference, if any."""
    words = before.rstrip().split()[-6:]
    for n, word in enumerate(words):
        if any(word.startswith(w) for w in _EXTERNAL_WORDS):
            previous = words[n - 1] if n else ""
            if previous in _SELF_WORDS:
                return None
            tail = words[n:]
            if (tail and tail[-1] in ("को", "का", "of")) or word.endswith(("को", "का")):
                return " ".join(words[max(0, n - 4) :])
    return None


def _effect(before: str, after: str) -> Effect | None:
    after = after.lstrip()
    if after.startswith(_NOTWITHSTANDING_AFTER):
        return "notwithstanding"
    if after.startswith(_EXCEPT_AFTER):
        return "except"
    lowered = before.rstrip().lower()
    if lowered.endswith(_NOTWITHSTANDING_BEFORE):
        return "notwithstanding"
    if lowered.endswith(_EXCEPT_BEFORE):
        return "except"
    return None


# ---------------------------------------------------------------- resolution


def _matches(node: ParsedNode, step: Step) -> bool:
    if node.ordinal is None or node.kind != step.level:
        return False
    a, b = node.ordinal, step.ordinal
    letters = ("consonant", "latin")
    same_series = a.series == b.series or (a.series in letters and b.series in letters)
    return same_series and a.sort_key == b.sort_key


def _descend(start: list[ParsedNode], chain: tuple[Step, ...]) -> ParsedNode | None:
    candidates = start
    node: ParsedNode | None = None
    for step in chain:
        node = next((c for c in candidates if _matches(c, step)), None)
        if node is None:
            # a clause may sit directly under a section or under its subsection
            return None
        candidates = node.children
    return node


def resolve(reference: Reference, at: ParsedNode, root: ParsedNode) -> Resolution:
    chain = reference.chain
    if reference.external is not None:
        return Resolution(reference, "external", detail=reference.external)
    head = chain[0]
    if head.level == "instrument":
        return Resolution(reference, "cross_instrument", remaining=chain[1:])
    nodes = root.walk()
    if head.level in ("section", "chapter", "part", "schedule"):
        tops = [n for n in nodes if n.kind == head.level]
        target = _descend(tops, chain)
        if target is None:
            return Resolution(
                reference, "unresolved", detail=f"no {_describe(chain)} in this instrument"
            )
        return Resolution(reference, "resolved", target)
    for anchor in [at, *at.ancestors()]:
        target = _descend(anchor.children, chain)
        if target is not None:
            return Resolution(reference, "resolved", target)
    return Resolution(
        reference, "unresolved", detail=f"no {_describe(chain)} in any provision enclosing this one"
    )


def resolve_in(chain: tuple[Step, ...], root: ParsedNode) -> ParsedNode | None:
    """Resolve the in-instrument part of a cross-instrument reference."""
    if not chain:
        return None
    tops = [n for n in root.walk() if n.kind == chain[0].level]
    return _descend(tops, chain)


def _describe(chain: tuple[Step, ...]) -> str:
    return " / ".join(f"{s.level} {s.ordinal.raw}" for s in chain)


def year_of(ordinal: Ordinal | None) -> int | None:
    """``०७९`` → 2079 (the Bikram Sambat century is implied)."""
    if ordinal is None:
        return None
    value = digit_value(ordinal.raw)
    if value is None:
        return None
    return 2000 + value if value < 100 else value
