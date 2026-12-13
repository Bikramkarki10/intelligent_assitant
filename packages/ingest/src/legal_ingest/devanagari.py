"""Devanagari character classes and structural well-formedness checks.

Used by the encoding detector (statistical signals) and by the flagger: a
token that still contains a structural anomaly after repair is flagged.
"""

from dataclasses import dataclass
from typing import Final

VIRAMA: Final = "्"
NUKTA: Final = "़"
ZWJ: Final = "‍"
ZWNJ: Final = "‌"
I_MATRA: Final = "ि"  # ि, drawn before its consonant cluster
RA: Final = "र"
REPH: Final = RA + VIRAMA

_CONSONANT_RANGES: Final = ((0x0915, 0x0939), (0x0958, 0x095F), (0x0978, 0x097F))
_INDEPENDENT_VOWEL_RANGES: Final = ((0x0904, 0x0914), (0x0960, 0x0961), (0x0972, 0x0977))
_MATRA_RANGES: Final = ((0x093A, 0x093B), (0x093E, 0x094C), (0x094E, 0x094F), (0x0955, 0x0957))
_MATRAS_EXTRA: Final = frozenset("ॢॣ")
MODIFIERS: Final = frozenset("ऀँंः")  # candrabindu, anusvara, visarga
DIGITS: Final = "०१२३४५६७८९"


def _in(ch: str, ranges: tuple[tuple[int, int], ...]) -> bool:
    if len(ch) != 1:  # "" at either end of the text
        return False
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in ranges)


def is_consonant(ch: str) -> bool:
    return _in(ch, _CONSONANT_RANGES)


def is_independent_vowel(ch: str) -> bool:
    return _in(ch, _INDEPENDENT_VOWEL_RANGES)


def is_matra(ch: str) -> bool:
    return _in(ch, _MATRA_RANGES) or ch in _MATRAS_EXTRA


def is_devanagari(ch: str) -> bool:
    return 0x0900 <= ord(ch) <= 0x097F or ch in (ZWJ, ZWNJ)


def is_dependent(ch: str) -> bool:
    """Signs that need a base: matras, virama, nukta, modifiers."""
    return is_matra(ch) or ch in (VIRAMA, NUKTA) or ch in MODIFIERS


@dataclass(frozen=True)
class Anomaly:
    offset: int
    kind: str  # "orphaned_matra" | "invalid_conjunct" | "zw_impossible"


@dataclass(frozen=True)
class StructureReport:
    clusters: int
    anomalies: tuple[Anomaly, ...]

    def count(self, kind: str) -> int:
        return sum(1 for a in self.anomalies if a.kind == kind)

    @property
    def ratio(self) -> float:
        return len(self.anomalies) / self.clusters if self.clusters else 0.0


def analyse(text: str) -> StructureReport:
    """Find positions where the text cannot be well-formed logical-order Devanagari.

    * orphaned_matra: a matra, virama, nukta or modifier with no base (start of
      word, after a space, after punctuation) or a matra directly after another
      matra or after an independent vowel;
    * invalid_conjunct: a virama followed by a matra, vowel, virama or modifier,
      or a virama that does not follow a consonant;
    * zw_impossible: ZWJ/ZWNJ anywhere except directly after a virama (or
      directly before one, as in eyelash ra ``र‍्``).
    """
    anomalies: list[Anomaly] = []
    clusters = 0
    for i, ch in enumerate(text):
        prev = text[i - 1] if i else ""
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if is_consonant(ch) or is_independent_vowel(ch):
            clusters += 1
            continue
        if ch in (ZWJ, ZWNJ):
            if VIRAMA not in (prev, nxt):
                anomalies.append(Anomaly(i, "zw_impossible"))
            continue
        if ch == VIRAMA:
            base = text[i - 2] if prev == NUKTA and i >= 2 else prev
            if (not is_consonant(base) and base != ZWJ) or (
                nxt and (is_dependent(nxt) or is_independent_vowel(nxt))
            ):
                anomalies.append(Anomaly(i, "invalid_conjunct"))
            continue
        if ch == NUKTA:
            if not is_consonant(prev):
                anomalies.append(Anomaly(i, "orphaned_matra"))
            continue
        if prev == VIRAMA:
            continue  # already counted as an invalid conjunct at the virama
        if is_matra(ch):
            base = text[i - 2] if prev == NUKTA and i >= 2 else prev
            if not is_consonant(base):
                anomalies.append(Anomaly(i, "orphaned_matra"))
            continue
        if ch in MODIFIERS and not (
            is_consonant(prev)
            or is_matra(prev)
            or is_independent_vowel(prev)
            or prev == NUKTA
            or (ch != prev and prev in MODIFIERS)
        ):
            anomalies.append(Anomaly(i, "orphaned_matra"))
    return StructureReport(clusters=clusters, anomalies=tuple(anomalies))
