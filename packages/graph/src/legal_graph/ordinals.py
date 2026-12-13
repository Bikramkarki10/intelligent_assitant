"""Ordinals: the surface form of a provision number and its integer sort key.

Nepali legislation numbers provisions with digits (``३२``), consonants in
alphabet order (``क ख ग ...``), and occasionally vowels (``अ आ इ ...``).
English instruments use digits, Latin letters and lower-case roman numerals.
Inserted provisions carry a suffix (``६क`` after ``६``, ``क१`` after ``क``).

``ordinal_normalised`` is the face value: ``३२`` = 32, ``क`` = 1, ``ग`` = 3.
An inserted ordinal has the face value of its base (``६क`` = 6); siblings
sort by ``sort_key`` = (face value, suffix rank), which puts ``६`` < ``६क`` <
``६ख`` < ``७``.
"""

from dataclasses import dataclass
from typing import Literal

# The consonant order of the Nepali alphabet (वर्णमाला), as used for खण्ड.
CONSONANTS = [
    "क",
    "ख",
    "ग",
    "घ",
    "ङ",
    "च",
    "छ",
    "ज",
    "झ",
    "ञ",
    "ट",
    "ठ",
    "ड",
    "ढ",
    "ण",
    "त",
    "थ",
    "द",
    "ध",
    "न",
    "प",
    "फ",
    "ब",
    "भ",
    "म",
    "य",
    "र",
    "ल",
    "व",
    "श",
    "ष",
    "स",
    "ह",
    "क्ष",
    "त्र",
    "ज्ञ",
]
VOWELS = ["अ", "आ", "इ", "ई", "उ", "ऊ", "ए", "ऐ", "ओ", "औ"]
DEVANAGARI_DIGITS = "०१२३४५६७८९"
LATIN = "abcdefghijklmnopqrstuvwxyz"
_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}

Series = Literal["number", "consonant", "vowel", "latin", "roman"]


@dataclass(frozen=True)
class Ordinal:
    raw: str
    """As printed, e.g. ``३२``, ``क``, ``६क``, ``iv``."""
    series: Series
    value: int
    """Face value: ``ordinal_normalised``."""
    suffix: int = 0
    """Rank of an insertion suffix: 0 for none, ``क``/``1``/``a`` = 1, ..."""

    @property
    def sort_key(self) -> tuple[int, int]:
        return (self.value, self.suffix)

    def latin(self) -> str:
        """The form used in English citation labels: ``३२`` → ``32``, ``ग`` → ``c``."""
        if self.series == "number":
            base = str(self.value)
            return base + (LATIN[self.suffix - 1] if self.suffix else "")
        if self.series in ("consonant", "vowel", "latin"):
            base = _letters(self.value)
            return base + (str(self.suffix) if self.suffix else "")
        return self.raw


def _letters(value: int) -> str:
    return LATIN[(value - 1) % 26] * ((value - 1) // 26 + 1)


def digit_value(text: str) -> int | None:
    """``३२`` or ``32`` → 32; anything else → None."""
    if not text:
        return None
    out = 0
    for ch in text:
        if "0" <= ch <= "9":
            out = out * 10 + ord(ch) - ord("0")
        elif ch in DEVANAGARI_DIGITS:
            out = out * 10 + DEVANAGARI_DIGITS.index(ch)
        else:
            return None
    return out


def _letter_rank(text: str, alphabet: tuple[str, ...] | list[str]) -> int | None:
    return alphabet.index(text) + 1 if text in alphabet else None


def _split_consonant(text: str) -> tuple[str, str]:
    """Longest alphabet consonant at the start of ``text`` (conjuncts first)."""
    for letter in sorted(CONSONANTS + VOWELS, key=len, reverse=True):
        if text.startswith(letter):
            return letter, text[len(letter) :]
    return "", text


def parse_ordinal(raw: str) -> Ordinal | None:
    """Parse a bare ordinal (no brackets, no trailing full stop)."""
    raw = raw.strip()
    if not raw:
        return None
    if digit_value(raw[0]) is not None:
        return _numeric(raw)
    letter, rest = _split_consonant(raw)
    if letter:
        suffix = digit_value(rest) if rest else 0
        if suffix is None:
            return None
        series: Series = "consonant" if letter in CONSONANTS else "vowel"
        alphabet = CONSONANTS if letter in CONSONANTS else VOWELS
        return Ordinal(raw, series, alphabet.index(letter) + 1, suffix)
    return _latin(raw)


def _numeric(raw: str) -> Ordinal | None:
    """Digits, optionally followed by one inserted letter: ``६क``, ``6A``."""
    i = 0
    while i < len(raw) and digit_value(raw[i]) is not None:
        i += 1
    value = digit_value(raw[:i]) or 0
    rest = raw[i:]
    if not rest:
        return Ordinal(raw, "number", value)
    suffix = _letter_rank(rest, CONSONANTS)
    if suffix is None and len(rest) == 1 and rest.lower() in LATIN:
        suffix = LATIN.index(rest.lower()) + 1
    return Ordinal(raw, "number", value, suffix) if suffix else None


def _latin(raw: str) -> Ordinal | None:
    lowered = raw.lower()
    if not (lowered.isascii() and lowered.isalpha()):
        return None
    roman = roman_value(lowered)
    if roman is not None and lowered != "i" and set(lowered) <= set("ivx"):
        return Ordinal(raw, "roman", roman)
    if len(set(lowered)) == 1:  # a, b, ..., z, aa, bb
        return Ordinal(raw, "latin", LATIN.index(lowered[0]) + 1 + 26 * (len(lowered) - 1))
    return None


def as_roman(ordinal: Ordinal) -> Ordinal | None:
    """Reinterpret a Latin letter that is also a roman numeral (``i``, ``v``, ``x``)."""
    if ordinal.series == "latin" and (value := roman_value(ordinal.raw.lower())) is not None:
        return Ordinal(ordinal.raw, "roman", value)
    return ordinal if ordinal.series == "roman" else None


def roman_value(text: str) -> int | None:
    if not text or any(c not in _ROMAN for c in text):
        return None
    total = 0
    for i, c in enumerate(text):
        value = _ROMAN[c]
        if i + 1 < len(text) and _ROMAN[text[i + 1]] > value:
            total -= value
        else:
            total += value
    return total
