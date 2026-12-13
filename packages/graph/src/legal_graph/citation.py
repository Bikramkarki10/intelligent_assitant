"""The citation grammar: ``format`` a provision's citation, ``parse`` one back.

Both functions are pure. ``format`` renders from node metadata (kinds,
ordinals, the instrument's citable title, the page), never from provision
text. ``parse`` reads what practitioners and courts write, in either script
and with numerals in either script, and checks it against a ``CitationIndex``
of every provision. It returns:

* ``NodeRef``: exactly one provision satisfies the citation;
* ``Ambiguous``: several do; every candidate is returned, none is chosen;
* ``Unresolved``: none does, or the text is not a citation.

Parsing runs in three steps:

1. **Normalise.** NFC; Devanagari digits become ASCII; lower case; spaces,
   commas and quotation marks are removed. "Missing spaces" are therefore the
   normal case, not a special one.
2. **Find the instrument.** The longest instrument alias in the string (a
   title, ``निर्देशन नं. १/०८१``, ``Directive No. 1/081``, ...) is cut out.
3. **Tokenise and parse the provision.** Longest match over the alias table
   (``ALIASES``), then a recursive-descent grammar::

       citation := part ( SEP part )*
       part     := LEVEL [NO] [ORD] PAREN*  |  ATTACH [NTH] PAREN*  |  PAREN+
                 | PAGE NUM  |  INSTRUMENT  |  THIS

   ``दफा ३२(१)(ग)``, ``दफा ३२ को उपदफा (१) को खण्ड (ग)``, ``s.32(1)(c)``,
   ``clause (c) of sub-section (1) of section 32`` (read bottom-up and
   reversed) all give the same chain. A bracketed ordinal with no word before
   it gets its kind from the index: after a section, ``(a)`` may be a clause
   or an ``(अ)``-series subsection, and whichever exists is meant. If both
   exist, the answer is ``Ambiguous``.

A chain that starts at a section, chapter or schedule is absolute. One that
starts lower (``उपदफा (२) को खण्ड (ग)``) is relative to the citing provision
(``Context.from_address``), nearest enclosing provision first.
"""

import itertools
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

from legal_graph.ordinals import (
    CONSONANTS,
    DEVANAGARI_DIGITS,
    LATIN,
    Ordinal,
    as_roman,
    parse_ordinal,
)

Step = tuple[str, int, int, str]
"""(kind, face value, insertion suffix, series class): ``("clause", 3, 0, "l")`` is
``(ग)``. The class is ``n`` for numbers (and roman numerals) and ``l`` for letters:
a point numbered ``९`` is not cited by ``(झ)``, although both have the value 9."""
Address = tuple[Step, ...]
"""A provision's place in its instrument, as citations name it: chapters are
left out above a section, because sections are numbered through the instrument."""

Lang = Literal["ne", "en"]
Style = Literal["short", "full", "pinpoint"]
STYLES: tuple[Style, ...] = ("short", "full", "pinpoint")
LANGS: tuple[Lang, ...] = ("ne", "en")

DIVISIONS = ("part", "chapter", "schedule")
ATTACHMENTS = ("proviso", "explanation")
_IMPLICIT_AFTER: dict[str | None, tuple[str, ...]] = {
    "section": ("subsection", "clause"),
    "subsection": ("clause",),
    "clause": ("subclause",),
    "proviso": ("clause",),
    "explanation": ("clause",),
    None: ("subsection", "clause", "subclause"),
}


# ---------------------------------------------------------------- metadata


@dataclass(frozen=True)
class InstrumentEntry:
    urn: str
    instrument_type: str
    citation_title_ne: str | None = None
    citation_title_en: str | None = None
    title_ne: str | None = None
    title_en: str | None = None
    number: int | None = None
    year_bs: int | None = None

    @property
    def is_directive(self) -> bool:
        return self.instrument_type == "directive"

    def title(self, lang: Lang) -> str:
        if lang == "en":
            return self.citation_title_en or self.title_en or self.title("ne")
        return self.citation_title_ne or self.title_ne or self.urn


@dataclass(frozen=True)
class MetaStep:
    kind: str
    raw: str
    """The ordinal as printed (``३२``, ``ग``); for an attachment, its word."""
    value: int
    suffix: int = 0

    @property
    def key(self) -> Step:
        if self.kind in ATTACHMENTS or not self.raw:
            return (self.kind, self.value, self.suffix, "n")
        ordinal = parse_ordinal(self.raw)
        if ordinal is None:
            return (self.kind, self.value, self.suffix, "n")
        # the reading the parser chose: "(i)" after "(h)" is a letter, under "(b)" a numeral
        chosen = next((o for o in readings(ordinal) if o.value == self.value), ordinal)
        return (self.kind, self.value, self.suffix, series_class(chosen))


@dataclass(frozen=True)
class NodeRef:
    instrument: str
    address: Address


@dataclass(frozen=True)
class NodeMeta:
    """Everything ``format`` may use. Provision text is deliberately absent."""

    id: str
    urn: str
    path: str
    instrument: InstrumentEntry
    steps: tuple[MetaStep, ...]
    page: int | None
    valid_from: datetime | None = None
    valid_to: datetime | None = None

    @property
    def address(self) -> Address:
        return tuple(s.key for s in self.steps)

    @property
    def ref(self) -> NodeRef:
        return NodeRef(self.instrument.urn, self.address)

    def in_force(self, at: datetime | None) -> bool:
        if at is None:
            return True
        starts = self.valid_from is None or self.valid_from <= at
        return starts and (self.valid_to is None or at < self.valid_to)


@dataclass(frozen=True)
class Ambiguous:
    candidates: tuple[NodeRef, ...]
    reason: str


@dataclass(frozen=True)
class Unresolved:
    reason: str


ParseResult = NodeRef | Ambiguous | Unresolved


# ---------------------------------------------------------------- words

WORDS_NE = {
    "act": {"section": "दफा", "subsection": "उपदफा"},
    "directive": {"section": "बुँदा", "subsection": "उपबुँदा"},
    "*": {
        "clause": "खण्ड",
        "subclause": "उपखण्ड",
        "chapter": "परिच्छेद",
        "part": "भाग",
        "schedule": "अनुसूची",
        "proviso": "प्रतिबन्धात्मक वाक्यांश",
        "explanation": "स्पष्टीकरण",
    },
}
WORDS_EN_SHORT = {
    "act": {"section": "s.", "subsection": "sub-s."},
    "directive": {"section": "pt.", "subsection": "sub-pt."},
    "*": {
        "clause": "cl.",
        "subclause": "sub-cl.",
        "chapter": "ch.",
        "part": "Part",
        "schedule": "sch.",
        "proviso": "proviso",
        "explanation": "explanation",
    },
}
WORDS_EN_FULL = {
    "act": {"section": "section", "subsection": "sub-section"},
    "directive": {"section": "point", "subsection": "sub-point"},
    "*": {
        "clause": "clause",
        "subclause": "sub-clause",
        "chapter": "chapter",
        "part": "part",
        "schedule": "schedule",
        "proviso": "proviso",
        "explanation": "explanation",
    },
}

ALIASES: dict[str, tuple[str, ...]] = {
    "section": (
        "दफा",
        "धारा",
        "बुँदा",
        "बूँदा",
        "बुदा",
        "बुंदा",
        "section",
        "sec.",
        "sec",
        "s.",
        "s",
        "point",
        "pt.",
        "pt",
        "para.",
    ),
    "subsection": (
        "उपदफा",
        "उप-दफा",
        "उपधारा",
        "उप-धारा",
        "उपबुँदा",
        "उपबूँदा",
        "उपबुदा",
        "उपबुंदा",
        "उप-बुँदा",
        "sub-section",
        "subsection",
        "sub-sec.",
        "subsec.",
        "subsec",
        "sub-s.",
        "sub-point",
        "subpoint",
        "sub-pt.",
    ),
    "clause": ("खण्ड", "खंड", "clause", "cl.", "cl", "cls."),
    "subclause": ("उपखण्ड", "उप-खण्ड", "उपखंड", "sub-clause", "subclause", "sub-cl.", "subcl."),
    "chapter": ("परिच्छेद", "chapter", "chap.", "ch.", "ch"),
    "part": ("भाग", "part"),
    "schedule": ("अनुसूची", "schedule", "sched.", "sch.", "sch"),
    "proviso": ("प्रतिबन्धात्मक वाक्यांश", "प्रतिबन्धात्मक", "proviso", "prov."),
    "explanation": ("स्पष्टीकरण", "explanation", "expln.", "expl."),
}
"""Every word accepted for each kind of provision. Squeezed (no spaces) on use."""

_NUMBER_LABELS = ("नं.", "नं", "न.", "no.", "no", "number")
_SEPARATORS = (
    "को",
    "का",
    "of",
    "the",
    "in",
    "-",
    "–",
    "—",
    ".",
    ":",
    ";",
    "मा",
    "बमोजिम",
    "अनुसार",
    "अन्तर्गत",
    "ले",
    "under",
)
_PAGES = ("पृष्ठ", "पृ.", "page", "pp.", "p.")
_THIS = (
    "यसैऐनको",
    "यसैऐन",
    "यसऐनको",
    "यसऐन",
    "योऐन",
    "यसैनिर्देशनको",
    "यसैनिर्देशन",
    "यसनिर्देशनको",
    "यसनिर्देशन",
    "thisact",
    "thisdirective",
)
_LISTS = ("र", "वा", "तथा", "and", "or", "&", ",")
_RANGES = ("देखि", "to")


# ---------------------------------------------------------------- format


def series_class(ordinal: Ordinal) -> str:
    return "n" if ordinal.series in ("number", "roman") else "l"


def readings(ordinal: Ordinal) -> list[Ordinal]:
    """``(i)`` is the letter i or roman one; ``(v)`` the letter v or roman five."""
    out = [ordinal]
    raw = ordinal.raw.lower()
    if ordinal.series == "latin" and (roman := as_roman(ordinal)) is not None:
        out.append(roman)
    elif ordinal.series == "roman" and len(set(raw)) == 1:
        out.append(Ordinal(ordinal.raw, "latin", LATIN.index(raw[0]) + 1 + 26 * (len(raw) - 1)))
    return out


def _deva(n: int) -> str:
    return "".join(DEVANAGARI_DIGITS[int(d)] for d in str(n))


def _words(table: dict[str, dict[str, str]], entry: InstrumentEntry) -> dict[str, str]:
    return {**table["*"], **table["directive" if entry.is_directive else "act"]}


def _latin(step: MetaStep) -> str:
    """The ordinal for an English citation: ``३२`` → ``32``, ``ग`` → ``c``."""
    if not step.raw or step.raw.isascii():
        return step.raw
    ordinal = parse_ordinal(step.raw)
    return ordinal.latin() if ordinal else str(step.value)


def format(node: NodeMeta, lang: Lang, style: Style) -> str:
    """The canonical citation of ``node`` in ``lang`` and ``style``, from metadata only."""
    if style == "short":
        return _short(node, lang)
    text = _full(node, lang)
    if style == "pinpoint":
        if node.page is None:
            return text
        return f"{text}, पृष्ठ {_deva(node.page)}" if lang == "ne" else f"{text}, p. {node.page}"
    return text


def _short(node: NodeMeta, lang: Lang) -> str:
    words = _words(WORDS_NE if lang == "ne" else WORDS_EN_SHORT, node.instrument)
    out = ""
    for i, step in enumerate(node.steps):
        raw = step.raw if lang == "ne" else _latin(step)
        if step.kind in ATTACHMENTS:
            nth = step.value
            if lang == "ne":
                out += f" को {words[step.kind]}" + (f" ({_deva(nth)})" if nth > 1 else "")
            else:
                out += f", {words[step.kind]}" + (f" {nth}" if nth > 1 else "")
        elif i == 0 and step.kind in DIVISIONS:
            out = (
                words[step.kind]
                if not raw
                else (f"{words[step.kind]}-{raw}" if lang == "ne" else f"{words[step.kind]} {raw}")
            )
        elif i == 0:
            out = f"{words[step.kind]} {raw}"
        else:
            gap = " " if node.steps[i - 1].kind in ATTACHMENTS else ""
            out += f"{gap}({raw})"
    return out


def _full(node: NodeMeta, lang: Lang) -> str:
    words = _words(WORDS_NE if lang == "ne" else WORDS_EN_FULL, node.instrument)
    parts: list[str] = []
    for i, step in enumerate(node.steps):
        raw = step.raw if lang == "ne" else _latin(step)
        word = words[step.kind]
        if step.kind in ATTACHMENTS:
            nth = step.value
            parts.append(
                word + ((f" ({_deva(nth)})" if lang == "ne" else f" {nth}") if nth > 1 else "")
            )
        elif not raw:
            parts.append(word)
        elif i == 0 and step.kind in ("section", *DIVISIONS):
            parts.append(f"{word} {raw}")
        else:
            parts.append(f"{word} ({raw})")
    title = node.instrument.title(lang)
    if lang == "ne":
        return f"{title} को " + " को ".join(parts)
    return ", ".join(parts) + f" of {title}"


# ---------------------------------------------------------------- normalising


def squeeze(text: str) -> str:
    """NFC, ASCII digits, lower case, no spaces / commas / quotes / zero-width joiners."""
    out: list[str] = []
    text = unicodedata.normalize("NFC", text)
    for i, ch in enumerate(text):
        if ch in DEVANAGARI_DIGITS:
            out.append(str(DEVANAGARI_DIGITS.index(ch)))
        elif ch == "," and out and out[-1][-1:] in "0123456789)" and _item_follows(text, i + 1):
            out.append(",")  # "दफा २, ३", "खण्ड (ख), (ग)": a list, not section 23
        elif ch.isspace() or ch in ",‚“”‘’\"'`‌‍।":
            continue
        else:
            out.append(ch.lower())
    return "".join(out)


def _item_follows(text: str, i: int) -> bool:
    while i < len(text) and text[i].isspace():
        i += 1
    return i < len(text) and (text[i].isdigit() or text[i] in DEVANAGARI_DIGITS or text[i] == "(")


def instrument_aliases(entry: InstrumentEntry) -> set[str]:
    """Squeezed names an instrument is cited by."""
    names: set[str] = set()
    titles = [entry.citation_title_ne, entry.citation_title_en]
    if not entry.is_directive:  # a directive's subject title is not how it is cited
        titles += [entry.title_ne, entry.title_en]
    for title in filter(None, titles):
        names.add(title)
        if not entry.is_directive and entry.year_bs is not None:
            # with or without its year: "सार्वजनिक अभिलेख ऐन" / "... ऐन, २०८१"
            for year in (_deva(entry.year_bs), str(entry.year_bs)):
                if title.rstrip().endswith(year):
                    names.add(title.rstrip()[: -len(year)].rstrip(" ,"))
        if title.lower().startswith("the "):
            names.add(title[4:])
    if entry.is_directive and entry.number is not None and entry.year_bs is not None:
        n, y = entry.number, f"{entry.year_bs % 1000:03d}"
        for word in ("निर्देशन नं.", "निर्देशन नं", "निर्देशन", "directive no.", "directive"):
            names.add(f"{word} {n}/{y}")
            names.add(f"{word} {n}")
    return {squeeze(n) for n in names}


# ---------------------------------------------------------------- tokens

TokenKind = Literal[
    "level",
    "num",
    "paren",
    "letter",
    "sep",
    "nolabel",
    "page",
    "this",
    "instrument",
    "list",
    "range",
]


@dataclass(frozen=True)
class Token:
    kind: TokenKind
    text: str
    level: str | None = None
    ordinal: Ordinal | None = None


INSTRUMENT_MARK = "\x00"


def _vocabulary() -> list[tuple[str, TokenKind, str | None]]:
    vocab: list[tuple[str, TokenKind, str | None]] = []
    for kind, words in ALIASES.items():
        vocab += [(squeeze(w), "level", kind) for w in words]
    vocab += [(squeeze(w), "nolabel", None) for w in _NUMBER_LABELS]
    vocab += [(w, "sep", None) for w in _SEPARATORS]
    vocab += [(squeeze(w), "page", None) for w in _PAGES]
    vocab += [(w, "this", None) for w in _THIS]
    vocab += [(w, "list", None) for w in _LISTS]
    vocab += [(w, "range", None) for w in _RANGES]
    vocab += [("सम्म", "sep", None)]
    return sorted(vocab, key=lambda v: len(v[0]), reverse=True)


_VOCAB = _vocabulary()
_MATRAS = frozenset(chr(c) for c in range(0x093E, 0x094E)) | {"ं", "ँ", "ः"}


def _number(text: str, i: int) -> tuple[Token, int] | None:
    j = i
    while j < len(text) and text[j].isdigit():
        j += 1
    if j == i:
        return None
    k = j
    nxt = text[j : j + 1]
    after = text[j + 1 : j + 2]
    starts_word = any(text.startswith(word, j) for word, _, _ in _VOCAB)  # "२ र ३", "५ सम्म"
    if nxt and "क" <= nxt <= "ह" and not (after and after in _MATRAS | {"्"}) and not starts_word:
        k = j + 1  # an inserted section: ६क
    elif nxt.isascii() and nxt.isalpha() and not (after.isascii() and after.isalpha()):
        k = j + 1  # 32a
    ordinal = parse_ordinal(text[i:k])
    return (Token("num", text[i:k], ordinal=ordinal), k) if ordinal else None


def _paren(text: str, i: int) -> tuple[Token, int] | None:
    close = text.find(")", i + 1, i + 10)
    if close < 0:
        return None
    ordinal = parse_ordinal(text[i + 1 : close])
    return (Token("paren", text[i : close + 1], ordinal=ordinal), close + 1) if ordinal else None


def _letter(text: str, i: int) -> tuple[Token, int] | None:
    for letter in sorted(CONSONANTS, key=len, reverse=True):
        if text.startswith(letter, i):
            ordinal = parse_ordinal(letter)
            return Token("letter", letter, ordinal=ordinal), i + len(letter)
    j = i
    while j < len(text) and text[j].isascii() and text[j].isalpha():
        j += 1
    if j > i and (ordinal := parse_ordinal(text[i:j])) is not None:
        return Token("letter", text[i:j], ordinal=ordinal), j
    return None


def tokenize(text: str) -> list[Token] | Unresolved:
    tokens: list[Token] = []
    i = 0
    while i < len(text):
        if text[i] == INSTRUMENT_MARK:
            tokens.append(Token("instrument", text[i]))
            i += 1
            continue
        found = _paren(text, i) if text[i] == "(" else _number(text, i)
        if found is None:
            for word, kind, level in _VOCAB:
                if text.startswith(word, i):
                    found = (Token(kind, word, level), i + len(word))
                    break
        if found is None:
            found = _letter(text, i)
        if found is None:
            return Unresolved(f"not part of a citation: {text[i : i + 12]!r}")
        tokens.append(found[0])
        i = found[1]
    return tokens


# ---------------------------------------------------------------- grammar


@dataclass
class Segment:
    kind: str | None
    """None: a bracketed ordinal whose kind the index decides."""
    ordinal: Ordinal | None
    implicit: list[Ordinal] = field(default_factory=list)


@dataclass
class Parsed:
    segments: list[Segment] = field(default_factory=list)
    instrument: bool = False
    this: bool = False
    page: int | None = None


class _Grammar:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.i = 0
        self.saw_of = False

    def _peek(self) -> Token | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def _skip(self, *kinds: TokenKind) -> None:
        while (t := self._peek()) is not None and t.kind in kinds:
            self.saw_of = self.saw_of or t.text == "of"
            self.i += 1

    def parse(self) -> Parsed | Unresolved:
        out = Parsed()
        while (token := self._peek()) is not None:
            if token.kind == "sep":
                self._skip("sep")
            elif token.kind == "level":
                segment = self._level(token)
                if isinstance(segment, Unresolved):
                    return segment
                out.segments.append(segment)
            elif token.kind == "paren":
                out.segments.append(Segment(None, None, self._parens()))
            elif token.kind == "page":
                self.i += 1
                self._skip("sep")
                number = self._peek()
                if number is None or number.kind != "num" or number.ordinal is None:
                    return Unresolved("a page anchor needs a page number")
                out.page = number.ordinal.value
                self.i += 1
            elif token.kind == "instrument":
                out.instrument = True
                self.i += 1
            elif token.kind == "this":
                out.this = True
                self.i += 1
            elif token.kind in ("list", "range"):
                return Unresolved("a list or range cites several provisions; use parse_all")
            else:
                return Unresolved(f"unexpected {token.text!r}")
        tops = ("section", *DIVISIONS)
        segments = out.segments
        if (
            self.saw_of
            and len(segments) > 1
            and segments[-1].kind in tops
            and segments[0].kind not in tops
        ):
            # "clause (c) of sub-section (1) of section 32", "proviso of s. 9"
            out.segments.reverse()
        return out

    def _parens(self) -> list[Ordinal]:
        found: list[Ordinal] = []
        while (t := self._peek()) is not None and t.kind == "paren" and t.ordinal is not None:
            found.append(t.ordinal)
            self.i += 1
        return found

    def _level(self, token: Token) -> Segment | Unresolved:
        if token.level is None:
            return Unresolved(f"{token.text!r} names no kind of provision")
        kind = token.level
        self.i += 1
        self._skip("nolabel", "sep")
        nxt = self._peek()
        ordinal: Ordinal | None = None
        if kind in ATTACHMENTS:
            # an optional "(२)": which proviso; a letter in brackets is a clause under it
            if (
                nxt is not None
                and nxt.kind in ("paren", "num")
                and nxt.ordinal is not None
                and nxt.ordinal.series == "number"
            ):
                ordinal = nxt.ordinal
                self.i += 1
            return Segment(kind, ordinal or Ordinal("", "number", 1), self._parens())
        if nxt is not None and nxt.kind in ("num", "paren", "letter"):
            ordinal = nxt.ordinal
            self.i += 1
        elif kind == "schedule":
            ordinal = Ordinal("", "number", 1)  # an unnumbered schedule
        else:
            return Unresolved(f"{token.text!r} needs a number")
        return Segment(kind, ordinal, self._parens())


# ---------------------------------------------------------------- parse


@dataclass(frozen=True)
class Context:
    index: "CitationIndexLike"
    instrument: str | None = None
    """The governing instrument, when the citation does not name one."""
    from_address: Address | None = None
    """The citing provision, for relative citations such as ``उपदफा (२)``."""
    as_of: datetime | None = None


class CitationIndexLike(Protocol):
    """What ``parse`` needs from an index (see ``citation_index.CitationIndex``)."""

    def instrument_urns(self) -> Iterable[str]: ...

    def aliases(self) -> Sequence[tuple[str, frozenset[str]]]:
        """Squeezed instrument aliases and the instruments each names, longest first."""
        ...

    def has(self, urn: str, address: Address, as_of: datetime | None) -> bool: ...

    def addresses(self, urn: str, as_of: datetime | None) -> Iterable[Address]: ...


def _cut_instrument(text: str, index: CitationIndexLike) -> tuple[str, frozenset[str]]:
    for alias, urns in index.aliases():  # longest first
        at = text.find(alias)
        while at >= 0:
            end = at + len(alias)
            digit_run = alias[-1].isdigit() and end < len(text) and text[end].isdigit()
            if not digit_run:
                return text[:at] + INSTRUMENT_MARK + text[end:], urns
            at = text.find(alias, at + 1)
    return text, frozenset()


def _chains(segments: list[Segment]) -> list[Address]:
    """Every concrete address the segments can denote: bracket kinds and the
    readings of ``(i)``-like ordinals are enumerated, then checked by grammar."""
    choices: list[list[Step]] = []
    for segment in segments:
        if segment.kind is not None and segment.ordinal is not None:
            choices.append(
                [
                    (segment.kind, o.value, o.suffix, series_class(o))
                    for o in readings(segment.ordinal)
                ]
            )
        for ordinal in segment.implicit:
            choices.append(
                [
                    (kind, o.value, o.suffix, series_class(o))
                    for kind in ("subsection", "clause", "subclause")
                    for o in readings(ordinal)
                ]
            )
    return [address for address in itertools.product(*choices) if _well_formed(address)]


def _well_formed(address: Address) -> bool:
    """Bracket kinds must follow the grammar: (१) after a section is a subsection, ..."""
    previous: str | None = None
    for kind, _, _, _ in address:
        if previous is not None and kind in ("subsection", "clause", "subclause"):
            allowed = _IMPLICIT_AFTER.get(previous, ())
            if kind not in allowed:
                return False
        previous = kind
    return True


def parse(citation: str, context: Context) -> ParseResult:
    """Parse one citation; see the module docstring. A list is ``Unresolved``:
    it cites several provisions (see ``parse_all``)."""
    text, named = _cut_instrument(squeeze(citation), context.index)
    tokens = tokenize(text)
    if isinstance(tokens, Unresolved):
        return tokens
    return _parse_tokens(tokens, named, citation, context)


def parse_all(citation: str, context: Context) -> list[ParseResult]:
    """Parse a citation that may list or range over provisions: one result each.

    ``दफा २, ३ र ५`` → three; ``दफा ३ को उपदफा (१) र (२)`` → two, sharing the
    prefix; ``दफा ३ देखि ५ सम्म`` → three.
    """
    text, named = _cut_instrument(squeeze(citation), context.index)
    tokens = tokenize(text)
    if isinstance(tokens, Unresolved):
        return [tokens]
    groups: list[list[Token]] = [[]]
    for token in tokens:
        if token.kind == "list":
            groups.append([])
        else:
            groups[-1].append(token)
    items = [item for group in groups for item in _expand_range(group)]
    first = items[0]
    ordinal_at = [i for i, t in enumerate(first) if t.kind in ("num", "paren", "letter")]
    results = []
    for item in items:
        inherits = item is not first and ordinal_at and not any(t.kind == "level" for t in item)
        whole = first[: ordinal_at[-1]] + item if inherits else item  # "दफा ३ को उपदफा" + "(२)"
        results.append(_parse_tokens(whole, named, citation, context))
    return results


def _expand_range(group: list[Token]) -> list[list[Token]]:
    at = next((i for i, t in enumerate(group) if t.kind == "range"), None)
    if at is None or at == 0 or at + 1 >= len(group):
        return [group]
    lo, hi = group[at - 1].ordinal, group[at + 1].ordinal
    if lo is None or hi is None or lo.series != hi.series or not 0 < hi.value - lo.value <= 50:
        return [group]
    head, tail = group[: at - 1], group[at + 2 :]
    return [
        [*head, Token("num", str(v), ordinal=Ordinal(str(v), "number", v)), *tail]
        for v in range(lo.value, hi.value + 1)
    ]


def _parse_tokens(
    tokens: list[Token], named: frozenset[str], citation: str, context: Context
) -> ParseResult:
    parsed = _Grammar(tokens).parse()
    if isinstance(parsed, Unresolved):
        return parsed
    if not parsed.segments:
        return Unresolved("cites an instrument, not a provision" if named else "no provision cited")
    if named:
        instruments = set(named)
    elif parsed.this or context.instrument is not None:
        if context.instrument is None:
            return Unresolved("'this Act' needs a governing instrument in the context")
        instruments = {context.instrument}
    else:
        instruments = set(context.index.instrument_urns())
    chains = _chains(parsed.segments)
    head = parsed.segments[0].kind
    if head in ("section", *DIVISIONS):
        matches = {
            NodeRef(urn, chain)
            for urn in instruments
            for chain in chains
            if context.index.has(urn, chain, context.as_of)
        }
    else:
        matches = _relative(chains, instruments, context)
    if not matches:
        return Unresolved(f"no provision matches {citation!r}")
    if len(matches) == 1:
        return next(iter(matches))
    return Ambiguous(
        tuple(sorted(matches, key=lambda r: (r.instrument, r.address))),
        f"{len(matches)} provisions match {citation!r}",
    )


def _relative(chains: list[Address], instruments: set[str], context: Context) -> set[NodeRef]:
    """A chain below section level: nearest enclosing provision of the citing one first."""
    if context.from_address is not None and len(instruments) == 1:
        urn = next(iter(instruments))
        start = context.from_address
        for cut in range(len(start), -1, -1):
            prefix = start[:cut]
            found = {
                NodeRef(urn, prefix + chain)
                for chain in chains
                if _well_formed(prefix + chain)
                and context.index.has(urn, prefix + chain, context.as_of)
            }
            if found:
                return found
        return set()
    # no citing provision: every provision the chain could be under is a candidate
    return {
        NodeRef(urn, address)
        for urn in instruments
        for address in context.index.addresses(urn, context.as_of)
        for chain in chains
        if len(address) > len(chain) and address[-len(chain) :] == chain
    }
