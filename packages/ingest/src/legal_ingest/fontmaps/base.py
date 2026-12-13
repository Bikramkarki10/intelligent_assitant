"""Generic engine for legacy Devanagari font maps.

Legacy fonts (Preeti, Kantipur, ...) put Devanagari glyphs on ASCII/Latin-1
code points and store text in *visual* glyph order. Converting a run is:

1. map code points to Unicode, longest key first. Keys may span several
   glyphs (``cf`` = अ + ा-bar = आ). The pre-base i-matra and the reph map to
   placeholders, because they still sit in their visual position;
2. move each pre-base ि after the consonant cluster it is drawn in front of;
3. move each reph before the syllable it is drawn above;
4. move anusvara/candrabindu typed before a matra to after it, and a matra
   typed between a half-form and its full consonant to after the cluster;
5. NFC.

Every character keeps the origins of the glyphs it came from. Code points the
map does not know are kept as they are and reported, never guessed.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from legal_ingest.anchored import AnchoredChar, AnchoredText, Origin, nfc
from legal_ingest.devanagari import (
    I_MATRA,
    MODIFIERS,
    NUKTA,
    RA,
    VIRAMA,
    is_consonant,
    is_matra,
)

PRE_BASE_I = ""  # placeholder: ि still in front of its cluster
REPH_MARK = ""  # placeholder: र् still after its syllable
PASSTHROUGH = frozenset(" \n\t")


@dataclass(frozen=True)
class Conversion:
    text: AnchoredText
    unmapped: tuple[int, ...]
    """Offsets in ``text`` of code points the map did not know (kept unchanged)."""


@dataclass(frozen=True)
class FontMap:
    family: str
    font_name_signatures: tuple[str, ...]
    glyphs: Mapping[str, str]
    common_words: frozenset[str] = field(default=frozenset())
    """Frequent words, used to recognise this encoding when the font name is not known."""

    @property
    def _max_key(self) -> int:
        return max(len(k) for k in self.glyphs)

    def convert(self, run: AnchoredText) -> Conversion:
        mapped, unmapped_chars = self._map(run)
        chars = _move_pre_base_i(mapped)
        chars = _move_reph(chars)
        chars = _move_modifiers_after_matras(chars)
        chars = _move_matra_after_half_form_cluster(chars)
        text = nfc(AnchoredText(tuple(chars)))
        unmapped = tuple(i for i, c in enumerate(text) if c in unmapped_chars)
        return Conversion(text=text, unmapped=unmapped)

    def _map(self, run: AnchoredText) -> tuple[list[AnchoredChar], set[AnchoredChar]]:
        out: list[AnchoredChar] = []
        unmapped: set[AnchoredChar] = set()
        raw = run.text
        i = 0
        while i < len(raw):
            for size in range(min(self._max_key, len(raw) - i), 0, -1):
                key = raw[i : i + size]
                if key in self.glyphs:
                    origin = run.origin_of(i, i + size)
                    out.extend(AnchoredChar(c, origin) for c in self.glyphs[key])
                    i += size
                    break
            else:
                char = run[i]
                out.append(char)
                if char.char not in PASSTHROUGH:
                    unmapped.add(char)
                i += 1
        return out, unmapped


def _cluster_end(chars: list[AnchoredChar], start: int) -> int:
    """End of the consonant cluster starting at ``start`` (C[़](्C[़])*), or start if none."""
    if start >= len(chars) or not is_consonant(chars[start].char):
        return start
    i = start + 1
    while True:
        if i < len(chars) and chars[i].char == NUKTA:
            i += 1
        if i + 1 < len(chars) and chars[i].char == VIRAMA and is_consonant(chars[i + 1].char):
            i += 2
            continue
        return i


def _cluster_start(chars: list[AnchoredChar], end: int) -> int:
    """Start of the syllable ending just before ``end``: (C[़]्)*C[़] then matras/modifiers."""
    i = end
    while i > 0 and (is_matra(chars[i - 1].char) or chars[i - 1].char in MODIFIERS):
        i -= 1
    if i > 0 and chars[i - 1].char == NUKTA:
        i -= 1
    if i == 0 or not is_consonant(chars[i - 1].char):
        return end  # no host: leave the reph where it is
    i -= 1
    while i >= 2 and chars[i - 1].char == VIRAMA and is_consonant(chars[i - 2].char):
        i -= 2
    return i


def _move_pre_base_i(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    out = list(chars)
    i = 0
    while i < len(out):
        if out[i].char == PRE_BASE_I:
            mark = out.pop(i)
            end = _cluster_end(out, i)
            out.insert(end, AnchoredChar(I_MATRA, mark.origin))
            i = end + 1
        else:
            i += 1
    return out


def _move_reph(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    out = list(chars)
    i = 0
    while i < len(out):
        if out[i].char == REPH_MARK:
            mark = out.pop(i)
            start = _cluster_start(out, i)
            out[start:start] = [AnchoredChar(RA, mark.origin), AnchoredChar(VIRAMA, mark.origin)]
            i += 2
        else:
            i += 1
    return out


def _move_modifiers_after_matras(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    out = list(chars)
    i = 0
    while i + 1 < len(out):
        if out[i].char in "ँं" and is_matra(out[i + 1].char):
            out[i], out[i + 1] = out[i + 1], out[i]
            i = max(i - 1, 0)
        else:
            i += 1
    return out


def _move_matra_after_half_form_cluster(chars: list[AnchoredChar]) -> list[AnchoredChar]:
    out = list(chars)
    i = 1
    while i < len(out):
        if out[i - 1].char == VIRAMA and is_matra(out[i].char):
            j = i
            while j < len(out) and is_matra(out[j].char):
                j += 1
            end = _cluster_end(out, j)
            if end > j:
                matras = out[i:j]
                out[i:end] = out[j:end] + matras
        i += 1
    return out


def origin_union(chars: list[AnchoredChar]) -> Origin:
    return frozenset().union(*(c.origin for c in chars))
