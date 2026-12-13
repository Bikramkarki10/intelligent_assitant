"""Terminals of the provision grammar: what a line starts with.

Each recogniser looks at the start of one line and either returns a
``Marker`` or ``None``. They are deliberately strict (a ``परिच्छेद`` heading
must be the whole line; a section number must be followed by a full stop and
a space) because the parser treats anything that is not a marker as running
text, and a false marker would move text into the wrong provision.
"""

from dataclasses import dataclass
from typing import Literal

from legal_graph.lines import DANDA, Line
from legal_graph.ordinals import (
    CONSONANTS,
    DEVANAGARI_DIGITS,
    Ordinal,
    as_roman,
    parse_ordinal,
    roman_value,
)

MarkerKind = Literal["part", "chapter", "section", "paren", "proviso", "explanation", "schedule"]

DASHES = "-–—"
SENTENCE_END = (DANDA, ":", "ः", "–", "-", "—", ".", ";", "|", "?", ",–", ":–")


@dataclass(frozen=True)
class Marker:
    kind: MarkerKind
    candidates: tuple[Ordinal, ...] = ()
    """Readings of the ordinal; ``(i)`` is both the letter i and roman one."""


def _is_digit(ch: str) -> bool:
    return "0" <= ch <= "9" or ch in DEVANAGARI_DIGITS


def _is_letter(ch: str) -> bool:
    return "ऀ" <= ch <= "ॿ" or ch.isalpha()


def _ordinal_word(text: str) -> str:
    """Digits with at most one inserted letter: ``६``, ``६क``, ``12A``."""
    i = 0
    while i < len(text) and _is_digit(text[i]):
        i += 1
    if not i:
        return ""
    for letter in CONSONANTS:
        if text.startswith(letter, i) and len(letter) == 1:
            return text[: i + 1]
    letter_follows = i < len(text) and text[i].isascii() and text[i].isalpha()
    if letter_follows and (i + 1 >= len(text) or not text[i + 1].isalpha()):
        return text[: i + 1]
    return text[:i]


def section_marker(text: str) -> Marker | None:
    """``३२. ...``, ``६क. ...``, ``5. ...``: an ordinal, a full stop, then space or end."""
    word = _ordinal_word(text)
    if not word or not text.startswith(".", len(word)):
        return None
    rest = text[len(word) + 1 :]
    if rest and not rest[0].isspace():
        return None
    ordinal = parse_ordinal(word)
    return Marker("section", (ordinal,)) if ordinal else None


def paren_marker(text: str) -> tuple[Marker, int] | None:
    """``(१)``, ``(क)``, ``(अ)``, ``(a)``, ``(iv)`` at the start, with its length."""
    if not text.startswith("("):
        return None
    close = text.find(")", 1, 8)
    if close < 0:
        return None
    if close + 1 < len(text) and not text[close + 1].isspace():
        return None
    raw = text[1:close]
    ordinal = parse_ordinal(raw)
    if ordinal is None:
        return None
    readings = [ordinal]
    if (roman := as_roman(ordinal)) is not None and roman != ordinal:
        readings.append(roman)
    return Marker("paren", tuple(readings)), close + 1


def _whole_line_heading(text: str, words: tuple[str, ...]) -> Ordinal | None:
    for word in words:
        if text.startswith(word):
            rest = text[len(word) :].lstrip(DASHES + " ").rstrip(" .:")
            if not rest:
                return None
            ordinal = parse_ordinal(rest)
            if ordinal is None and rest.isascii() and rest.isupper():
                value = roman_value(rest.lower())
                ordinal = Ordinal(rest, "roman", value) if value else None
            return ordinal
    return None


def division_marker(text: str) -> Marker | None:
    """A ``परिच्छेद-२`` / ``भाग-१`` / ``CHAPTER 2`` / ``PART I`` line (the whole line)."""
    if (ordinal := _whole_line_heading(text, ("परिच्छेद", "CHAPTER", "Chapter"))) is not None:
        return Marker("chapter", (ordinal,))
    if (ordinal := _whole_line_heading(text, ("भाग", "PART", "Part"))) is not None:
        return Marker("part", (ordinal,))
    return None


def schedule_marker(text: str) -> Marker | None:
    """``अनुसूची-१``, ``अनुसूची-१ (दफा ५ सँग सम्बन्धित)``, ``SCHEDULE 2``: the whole line."""
    for word in ("अनुसूची", "SCHEDULE", "Schedule"):
        if not text.startswith(word):
            continue
        rest = text[len(word) :]
        if "(" in rest:  # a trailing "(related to section N)" note
            rest, note = rest.split("(", 1)
            if not note.rstrip().endswith(")"):
                return None
        rest = rest.lstrip(DASHES + " ").rstrip(" .:")
        if not rest:
            return Marker("schedule", (Ordinal("", "number", 1),))
        ordinal = parse_ordinal(rest)
        return Marker("schedule", (ordinal,)) if ordinal else None
    return None


def proviso_start(text: str) -> bool:
    if text.startswith("तर"):
        rest = text[2:]
        return not rest or rest[0] in ", ‚" or rest.startswith("ः")
    return text.startswith(("Provided that", "Provided further", "Provided also", "Provided,"))


def explanation_start(text: str) -> bool:
    for word in ("स्पष्टीकरण", "Explanation"):
        if text.startswith(word):
            rest = text[len(word) :].lstrip(" ")
            return not rest or rest[0] in ":ः.(" + DASHES
    return False


def ends_sentence(text: str) -> bool:
    return text.rstrip().endswith(SENTENCE_END)


def _bracketed(text: str) -> Marker | None:
    found = paren_marker(text)
    return found[0] if found else None


_HEADINGS = (division_marker, schedule_marker, section_marker, _bracketed)


def classify(line: Line, previous: Line | None) -> Marker | None:
    text = line.text
    for recognise in _HEADINGS:
        if (marker := recognise(text)) is not None:
            return marker
    if previous is not None and not ends_sentence(previous.text):
        return None  # ``तर`` mid-sentence is the conjunction "but"
    if proviso_start(text):
        word = "Provided" if text.startswith("Provided") else "तर"
        return Marker("proviso", (Ordinal(word, "number", 0),))
    if explanation_start(text):
        word = "Explanation" if text.startswith("Explanation") else "स्पष्टीकरण"
        return Marker("explanation", (Ordinal(word, "number", 0),))
    return None


# ----------------------------------------------------------- inline splits


def _first_child_paren_after_heading(text: str) -> int | None:
    """Offset of a first-child ``(१)``/``(क)``/``(अ)`` that a section line runs into."""
    marker = section_marker(text)
    if marker is None:
        return None
    start = len(_ordinal_word(text)) + 1
    i = text.find("(", start)
    while i >= 0:
        between = text[start:i].strip()
        found = paren_marker(text[i:])
        if (
            found is not None
            and any(o.value == 1 and not o.suffix for o in found[0].candidates)
            and (not between or between.endswith((":", "ः", ":–", "ः–", ":-", ",–", ".—", "—")))
        ):
            return i
        i = text.find("(", i + 1)
    return None


def _inline_attachment(text: str) -> int | None:
    """Offset of a proviso or explanation that starts after a sentence inside the line."""
    for mark in (DANDA, ". "):
        i = text.find(mark)
        while i >= 0:
            j = i + len(mark)
            tail = text[j:].lstrip()
            if tail and (proviso_start(tail) or explanation_start(tail)):
                return len(text) - len(tail)
            i = text.find(mark, j)
    return None


def split_inline(lines: list[Line]) -> list[Line]:
    """Cut printed lines where a second provision starts on the same line."""
    out: list[Line] = []
    for line in lines:
        pending = [line]
        while pending:
            current = pending.pop(0)
            at = _first_child_paren_after_heading(current.text)
            if at is None:
                at = _inline_attachment(current.text)
            if at is None or at == 0:
                out.append(current)
                continue
            head, tail = current.cut(at)
            out.append(head)
            pending.insert(0, tail)
    return out
